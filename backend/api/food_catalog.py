"""Food catalogue: search, recents, and barcode lookup.

The catalogue (hearth.foods) holds Livsmedelsverket's generic foods plus every
Open Food Facts product someone has scanned. Search puts the user's own
history first (what they actually eat), then catalogue matches. A barcode
miss falls through to the Open Food Facts API and caches the product.
"""

from __future__ import annotations

import re
import uuid

import httpx
from pydantic import BaseModel, Field

from api.servings import (
    SINGLE_PACK_MAX_G, Food, Per100, Serving, normalize_servings, pick_default_unit, serving,
)

OFF_URL = "https://world.openfoodfacts.org/api/v2/product/{code}.json"
OFF_FIELDS = (
    "product_name,product_name_sv,product_name_en,generic_name_sv,brands,nutriments,"
    "serving_quantity,product_quantity,product_quantity_unit,quantity"
)
OFF_HEADERS = {"User-Agent": "Mealplanner/1.0 (personal calorie tracker; https://mealplanner.remmold.com)"}

_FOOD_COLS = (
    "source, source_id, name_sv, name_en, display_sv, display_en, brand, kcal, protein_g, "
    "carbs_g, fat_g, servings, default_unit"
)
_SEARCH_COLS = ["f.display_sv", "f.name_sv", "f.aliases", "f.display_en", "f.name_en", "f.brand"]


class FoodHit(BaseModel):
    """A search/recent/favourite result with the portion to suggest."""

    food: Food
    amount: float
    unit: str
    recent: bool = False
    favorite: bool = False


def food_from_row(r) -> Food:
    raw = r["servings"] or []
    servings = [Serving(**s) for s in raw] or [serving("g", 1)]
    display = r["display_sv"] or r["name_sv"]
    return Food(
        key=f"{r['source']}:{r['source_id']}",
        name=display,
        name_en=r["display_en"] or r["name_en"],
        official_name=r["name_sv"] if r["name_sv"] != display else None,
        brand=r["brand"],
        per100=Per100(
            kcal=float(r["kcal"]),
            protein_g=float(r["protein_g"]),
            carbs_g=float(r["carbs_g"]),
            fat_g=float(r["fat_g"]),
        ),
        servings=servings,
        default_unit=pick_default_unit(servings, r["default_unit"]),
    )


def catalogue_hit(food: Food) -> FoodHit:
    unit = food.default_unit
    return FoodHit(food=food, amount=1 if unit != "g" else 100, unit=unit)


def tokens(q: str) -> list[str]:
    words = [w for w in re.split(r"\s+", q.strip().lower()) if w]
    return [re.sub(r"([%_\\])", r"\\\1", w) for w in words][:5]


def _like_all(cols: list[str], toks: list[str], first_param: int) -> tuple[str, list[str]]:
    """AND over tokens, each token matching any of the columns (any order)."""
    parts, params = [], []
    for i, t in enumerate(toks):
        p = f"${first_param + i}"
        parts.append("(" + " OR ".join(f"{c} ILIKE {p}" for c in cols) + ")")
        params.append(f"%{t}%")
    return " AND ".join(parts), params


async def search_catalogue(conn, q: str, limit: int = 30, locale: str = "sv") -> list[Food]:
    return [food_from_row(r) for r in await search_catalogue_rows(conn, q, limit, locale)]


async def search_catalogue_rows(conn, q: str, limit: int = 30, locale: str = "sv") -> list:
    toks = tokens(q)
    if not toks:
        return []
    where, params = _like_all(_SEARCH_COLS, toks, 3)
    name = (
        "coalesce(f.display_en, f.name_en, f.display_sv, f.name_sv)" if locale.startswith("en")
        else "coalesce(f.display_sv, f.name_sv)"
    )
    # Lifesum-like ranking: the plain food ("Banan" for "banan"), then foods
    # whose name starts with the word ("Ris, kokt"), then a search word
    # ("mjölk" -> Mellanmjölk), then names merely starting with the letters
    # ("Mjölkpulver"), then the rest.
    norm = f"replace(lower({name}), ',', '')"
    return await conn.fetch(
        f"""
        SELECT f.id, {_FOOD_COLS}
        FROM hearth.foods f
        WHERE {where}
        ORDER BY
            CASE
                WHEN {norm} = $1 THEN 100
                WHEN {norm} LIKE $1 || ' %' THEN 80
                WHEN ' ' || lower(coalesce(f.aliases, '')) || ' ' LIKE '% ' || $1 || ' %' THEN 70
                WHEN {norm} LIKE $1 || '%' THEN 50
                WHEN {norm} LIKE '% ' || $1 || '%' THEN 40
                ELSE 0
            END DESC,
            similarity({name}, $1) DESC,
            length({name})
        LIMIT $2
        """,
        " ".join(toks), limit, *params,
    )


async def recent_hits(conn, q: str = "", limit: int = 30) -> list[FoodHit]:
    """The user's distinct logged foods, newest first, with the last portion used."""
    toks = tokens(q)
    where, params = _like_all(["l.food->>'name'", "coalesce(l.food->>'brand', '')"], toks, 2)
    rows = await conn.fetch(
        f"""
        SELECT food, amount, unit FROM (
            SELECT DISTINCT ON (l.food->>'key') l.food, l.amount, l.unit, l.created_at
            FROM hearth.food_log l
            WHERE l.food IS NOT NULL {"AND " + where if where else ""}
            ORDER BY l.food->>'key', l.created_at DESC
        ) d
        ORDER BY created_at DESC
        LIMIT $1
        """,
        limit, *params,
    )
    return [
        FoodHit(food=Food(**r["food"]), amount=float(r["amount"]), unit=r["unit"], recent=True)
        for r in rows
    ]


async def favorite_hits(conn) -> list[FoodHit]:
    rows = await conn.fetch(
        "SELECT food, amount, unit FROM hearth.food_favorites ORDER BY created_at DESC"
    )
    return [
        FoodHit(food=Food(**r["food"]), amount=float(r["amount"]), unit=r["unit"], favorite=True)
        for r in rows
    ]


def merge_hits(history: list[FoodHit], catalogue: list[Food], favorite_keys: set[str],
               limit: int = 30) -> list[FoodHit]:
    """History first, then catalogue. Livsmedelsverket has near-identical rows
    that share an everyday name (several "Potatis, kokt"); only the
    best-ranked one is shown."""
    seen: set[str] = set()
    names: set[tuple[str, str | None]] = set()
    out: list[FoodHit] = []
    for h in history:
        seen.add(h.food.key)
        names.add((h.food.name.lower(), h.food.brand))
        out.append(h)
    for f in catalogue:
        label = (f.name.lower(), f.brand)
        if f.key not in seen and label not in names:
            seen.add(f.key)
            names.add(label)
            out.append(catalogue_hit(f))
    for h in out:
        h.favorite = h.food.key in favorite_keys
    return out[:limit]


# ---------------------------------------------------------------------------
# Open Food Facts
# ---------------------------------------------------------------------------


def valid_barcode(code: str) -> bool:
    return bool(re.fullmatch(r"\d{8,14}", code))


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f >= 0 else None


def packaged_servings(
    serving_g: float | None, package_g: float | None, liquid: bool
) -> tuple[list[Serving], str]:
    """Servings + default unit for a packaged product (scanned or typed in from
    the label): the label's portion if it has one, else the whole pack when it
    is a single serving (a bar, a 33 cl can), else a glass for drinks, else g."""
    raw: list[tuple[str, float]] = []
    if serving_g:
        raw.append(("portion", serving_g))
    if package_g:
        raw.append(("forp", package_g))
    servings = normalize_servings(raw, liquid=liquid)
    units = {s.unit for s in servings}
    if "portion" in units:
        default = "portion"
    elif "forp" in units and package_g is not None and package_g <= SINGLE_PACK_MAX_G:
        default = "forp"
    elif liquid and "glas" in units:
        default = "glas"
    else:
        default = "g"
    return servings, default


def normalize_off(code: str, p: dict) -> dict | None:
    """An OFF product -> a hearth.foods row, or None when it can't be counted
    (no name, or no usable energy value)."""
    n = p.get("nutriments") or {}
    kcal = _num(n.get("energy-kcal_100g"))
    if kcal is None and _num(n.get("energy_100g")) is not None:
        kcal = round(_num(n.get("energy_100g")) / 4.184, 1)
    name = next(
        (s.strip() for s in (p.get("product_name_sv"), p.get("product_name"),
                             p.get("generic_name_sv"), p.get("product_name_en"))
         if isinstance(s, str) and s.strip()),
        None,
    )
    if kcal is None or kcal > 950 or not name:
        return None

    qty_unit = str(p.get("product_quantity_unit") or "").lower()
    quantity = str(p.get("quantity") or "").lower()
    liquid = qty_unit == "ml" or bool(re.search(r"\d\s*(ml|cl|dl|l)\b", quantity))
    servings, default = packaged_servings(
        _num(p.get("serving_quantity")), _num(p.get("product_quantity")), liquid
    )

    brand = str(p.get("brands") or "").split(",")[0].strip() or None
    en = p.get("product_name_en")
    return {
        "source_id": code,
        "name_sv": name,
        "name_en": en.strip() if isinstance(en, str) and en.strip() else None,
        "brand": brand,
        "liquid": liquid,
        "kcal": round(kcal, 1),
        "protein_g": round(_num(n.get("proteins_100g")) or 0.0, 1),
        "carbs_g": round(_num(n.get("carbohydrates_100g")) or 0.0, 1),
        "fat_g": round(_num(n.get("fat_100g")) or 0.0, 1),
        "servings": [s.model_dump() for s in servings],
        "default_unit": default,
    }


async def fetch_off(code: str) -> dict | None:
    async with httpx.AsyncClient(timeout=10, headers=OFF_HEADERS) as client:
        res = await client.get(OFF_URL.format(code=code), params={"fields": OFF_FIELDS})
    if res.status_code == 404:
        return None
    res.raise_for_status()
    body = res.json()
    if body.get("status") != 1 or not isinstance(body.get("product"), dict):
        return None
    return normalize_off(code, body["product"])


async def cached_barcode(conn, code: str):
    """A product typed in by hand wins over the Open Food Facts cache: it only
    exists because Open Food Facts didn't have (a usable) one."""
    return await conn.fetchrow(
        f"SELECT {_FOOD_COLS} FROM hearth.foods "
        "WHERE source IN ('custom', 'off') AND source_id = $1 "
        "ORDER BY source = 'custom' DESC LIMIT 1",
        code,
    )


async def store_food(conn, source: str, row: dict, created_by: str | None = None):
    return await conn.fetchrow(
        f"""
        INSERT INTO hearth.foods
            (source, source_id, name_sv, name_en, brand, liquid, kcal, protein_g, carbs_g,
             fat_g, servings, default_unit, created_by, updated_at)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13::uuid, now())
        ON CONFLICT (source, source_id) DO UPDATE SET
            name_sv = EXCLUDED.name_sv, name_en = EXCLUDED.name_en, brand = EXCLUDED.brand,
            liquid = EXCLUDED.liquid, kcal = EXCLUDED.kcal, protein_g = EXCLUDED.protein_g,
            carbs_g = EXCLUDED.carbs_g, fat_g = EXCLUDED.fat_g, servings = EXCLUDED.servings,
            default_unit = EXCLUDED.default_unit, updated_at = now()
        RETURNING {_FOOD_COLS}
        """,
        source, row["source_id"], row["name_sv"], row["name_en"], row["brand"], row["liquid"],
        row["kcal"], row["protein_g"], row["carbs_g"], row["fat_g"], row["servings"],
        row["default_unit"], created_by,
    )


class CustomFoodIn(BaseModel):
    """A product typed in from its label; values are per 100 g (or ml)."""

    barcode: str | None = None
    name: str = Field(min_length=1, max_length=120)
    brand: str | None = Field(None, max_length=80)
    kcal: float = Field(ge=0, le=950)
    protein_g: float = Field(0, ge=0, le=100)
    carbs_g: float = Field(0, ge=0, le=100)
    fat_g: float = Field(0, ge=0, le=100)
    package_g: float | None = Field(None, gt=0, le=5000)
    serving_g: float | None = Field(None, gt=0, le=2000)
    liquid: bool = False


def custom_row(body: CustomFoodIn) -> dict:
    servings, default = packaged_servings(body.serving_g, body.package_g, body.liquid)
    return {
        "source_id": body.barcode or f"u{uuid.uuid4().hex[:12]}",
        "name_sv": body.name.strip(),
        "name_en": None,
        "brand": (body.brand or "").strip() or None,
        "liquid": body.liquid,
        "kcal": round(body.kcal, 1),
        "protein_g": round(body.protein_g, 1),
        "carbs_g": round(body.carbs_g, 1),
        "fat_g": round(body.fat_g, 1),
        "servings": [s.model_dump() for s in servings],
        "default_unit": default,
    }


async def foods_by_ids(conn, ids: list[int]) -> dict[int, Food]:
    if not ids:
        return {}
    rows = await conn.fetch(
        f"SELECT id, {_FOOD_COLS} FROM hearth.foods WHERE id = ANY($1::bigint[])", ids
    )
    return {r["id"]: food_from_row(r) for r in rows}


async def resolve_food_key(conn, key: str) -> Food | None:
    """A food key as search/recents/favourites/barcode hand it out, back to the
    food: catalogue keys from hearth.foods, anything else (AI estimates the user
    logged before) from their own log or favourites. `conn` is a user_tx."""
    source, _, source_id = key.partition(":")
    snap = await _latest_snapshot(conn, key)
    if snap is not None and snap.user_edited:
        return snap
    if source in ("slv", "off", "custom") and source_id:
        row = await conn.fetchrow(
            f"SELECT {_FOOD_COLS} FROM hearth.foods WHERE source = $1 AND source_id = $2",
            source, source_id,
        )
        if row is not None:
            return food_from_row(row)
    return snap


async def _latest_snapshot(conn, key: str) -> Food | None:
    snap = await conn.fetchval(
        """
        SELECT food FROM (
            SELECT food, created_at FROM hearth.food_log WHERE food->>'key' = $1
            UNION ALL
            SELECT food, created_at FROM hearth.food_favorites WHERE food_key = $1
        ) s ORDER BY created_at DESC LIMIT 1
        """,
        key,
    )
    return Food(**snap) if snap else None
