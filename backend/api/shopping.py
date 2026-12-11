"""Shopping list generation: scale recipes by portions, consolidate,
unit-convert, order by store layout. Postgres-backed."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from api import recipe_lines as rl
from api.auth import CurrentUser, get_current_user
from api.db import get_current_household_id, user_tx
from api.store_sections import (
    SECTION_IDS,
    layout_error,
    section_for_category,
    section_for_usda_group,
    section_sort_index,
)
from api.models import (
    ShoppingExtraIn,
    ShoppingExtraOut,
    ShoppingListCategory,
    ShoppingListItem,
    ShoppingListOut,
    ShoppingRecipeSelection,
    ShoppingTemplateItemIn,
    ShoppingTemplateItemOut,
)

router = APIRouter(prefix="/shopping-lists", tags=["shopping"])


def _round_up(value: float, step: float) -> float:
    if step <= 0:
        return value
    return math.ceil(value / step) * step


async def _usda_meta_for(
    conn: asyncpg.Connection, fdc_ids: list[int]
) -> dict[int, dict]:
    """Map fdc_id -> {name, category} from USDA, with food_group mapped to
    our display category. Used as a fallback for ids outside the curated catalog."""
    if not fdc_ids:
        return {}
    from api.ingredients import clean_usda_name, map_food_group
    rows = await conn.fetch(
        "SELECT fdc_id, description, food_group FROM hearth.usda_ingredients "
        "WHERE fdc_id = ANY($1::int[])",
        list({int(f) for f in fdc_ids}),
    )
    return {
        r["fdc_id"]: {
            "name": clean_usda_name(r["description"]),
            "category": map_food_group(r["food_group"]),
            "food_group": r["food_group"],
        }
        for r in rows
    }


def legacy_line_key(fdc_id: int) -> str:
    return f"fdc:{fdc_id}"


def legacy_items(
    totals_g: dict[int, float],
    sources: dict[int, set[str]],
    notes: dict[int, str],
    meta: dict[int, dict],
    units: dict[int, dict],
) -> list[ShoppingListItem]:
    """Lines for legacy recipe ingredients and always-buy items, per canonical
    USDA food, unit-converted. Foods without a name in `meta` are left out."""
    items: list[ShoppingListItem] = []
    for fdc_id, grams in totals_g.items():
        info = meta.get(fdc_id)
        if not info:
            continue

        unit = units.get(fdc_id)
        if unit:
            raw = grams / unit["grams_per_unit"]
            display_qty = _round_up(raw, unit["round_step"])
            display_unit = unit["display_unit"]
        else:
            display_qty = _round_up(grams, 10)
            display_unit = "g"

        item_sources = sources.get(fdc_id, {"recipe"})
        if item_sources == {"template"}:
            source_label = "template"
        elif item_sources == {"recipe"}:
            source_label = "recipe"
        else:
            source_label = "both"

        items.append(ShoppingListItem(
            key=legacy_line_key(fdc_id),
            fdc_id=fdc_id,
            name=info["name"],
            category=info["category"] or "Other",
            quantity_g=round(grams, 1),
            display_quantity=display_qty,
            display_unit=display_unit,
            source=source_label,
            note=notes.get(fdc_id),
        ))
    return items


@router.post("/generate", response_model=ShoppingListOut)
async def generate_shopping_list(
    selections: list[ShoppingRecipeSelection],
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
    include_template: bool = True,
):
    from api.ingredients import load_all_curated_meta, resolve_fdc_id
    from api import catalog_cache

    curated = load_all_curated_meta()
    units = catalog_cache.get_units()

    totals_g: dict[int, float] = defaultdict(float)
    sources: dict[int, set[str]] = defaultdict(set)
    notes: dict[int, str] = {}
    missing: list[str] = []
    planned: list[rl.PlannedRecipe] = []

    async with user_tx(user) as conn:
        # Recipes + their ingredients, scaled by requested portions.
        for sel in selections:
            recipe = await conn.fetchrow(
                "SELECT servings FROM hearth.recipes WHERE id = $1::uuid",
                sel.recipe_id,
            )
            if recipe is None:
                missing.append(sel.recipe_id)
                continue

            servings = max(int(recipe["servings"] or 4), 1)
            scale = sel.portions / servings

            ing_rows = await conn.fetch(
                f"SELECT {rl.LINE_COLS} FROM hearth.recipe_ingredients "
                "WHERE recipe_id = $1::uuid",
                sel.recipe_id,
            )
            lines = [rl.line_from_row(r) for r in ing_rows]
            planned.append(rl.PlannedRecipe(lines=lines, servings=servings, portions=sel.portions))
            for ing in lines:
                if ing.is_product or ing.fdc_id is None or ing.quantity_g is None:
                    continue
                canonical = resolve_fdc_id(ing.fdc_id)
                totals_g[canonical] += ing.quantity_g * scale
                sources[canonical].add("recipe")

        # Household "always buy" template, if requested.
        if include_template:
            tmpl_rows = await conn.fetch(
                "SELECT fdc_id, quantity_g, note FROM hearth.shopping_list_template "
                "WHERE household_id = $1::uuid",
                household_id,
            )
            for row in tmpl_rows:
                canonical = resolve_fdc_id(row["fdc_id"])
                totals_g[canonical] += float(row["quantity_g"])
                sources[canonical].add("template")
                if row["note"]:
                    notes[canonical] = row["note"]

        # Store layout for category ordering.
        layout_rows = await conn.fetch(
            "SELECT category, sort_index FROM hearth.store_layout "
            "WHERE household_id = $1::uuid ORDER BY sort_index",
            household_id,
        )
        layout = {r["category"]: r["sort_index"] for r in layout_rows}

        products = await rl.load_products(
            conn, [ln.food_id for r in planned for ln in r.lines if ln.is_product]
        )
        product_items = rl.product_shopping_lines(planned, products)

        if not totals_g and not product_items:
            return ShoppingListOut(categories=[], missing_recipes=missing)

        # Resolve names + store sections.
        meta: dict[int, dict] = {}
        for fdc_id in totals_g:
            if fdc_id in curated:
                meta[fdc_id] = {
                    "name": curated[fdc_id]["simple_name"],
                    "category": section_for_category(curated[fdc_id]["category"]),
                }
        # USDA fallback for anything not in curated.
        missing_ids = [fid for fid in totals_g if fid not in meta]
        if missing_ids:
            for fdc_id, info in (await _usda_meta_for(conn, missing_ids)).items():
                meta[fdc_id] = {**info, "category": section_for_usda_group(info["food_group"])}

    grouped: dict[str, list[ShoppingListItem]] = defaultdict(list)
    for item in [*legacy_items(totals_g, sources, notes, meta, units), *product_items]:
        grouped[item.category].append(item)

    categories = []
    for category, items in grouped.items():
        items.sort(key=lambda it: it.name.lower())
        categories.append(ShoppingListCategory(
            category=category,
            sort_index=section_sort_index(category, layout),
            items=items,
        ))
    categories.sort(key=lambda c: (c.sort_index, c.category))

    return ShoppingListOut(
        categories=categories,
        missing_recipes=missing,
    )


# ----------------------------------------------------------------------------
# Store layout (per-household category ordering)
# ----------------------------------------------------------------------------


@router.get("/sections", response_model=list[str])
async def list_sections():
    """Every store section id in the default walking order."""
    return list(SECTION_IDS)


@router.get("/store-layout", response_model=list[str])
async def get_store_layout(
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    async with user_tx(user) as conn:
        rows = await conn.fetch(
            "SELECT category FROM hearth.store_layout "
            "WHERE household_id = $1::uuid ORDER BY sort_index",
            household_id,
        )
    return [r["category"] for r in rows]


@router.put("/store-layout", response_model=list[str])
async def update_store_layout(
    categories: list[str],
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    if (error := layout_error(categories)) is not None:
        raise HTTPException(400, error)
    async with user_tx(user) as conn:
        await conn.execute(
            "DELETE FROM hearth.store_layout WHERE household_id = $1::uuid",
            household_id,
        )
        for i, cat in enumerate(categories):
            await conn.execute(
                "INSERT INTO hearth.store_layout (household_id, category, sort_index) "
                "VALUES ($1::uuid, $2, $3)",
                household_id, cat, i,
            )
    return categories


# ----------------------------------------------------------------------------
# Shopping list template
# ----------------------------------------------------------------------------


async def _template_item_out(
    conn: asyncpg.Connection,
    fdc_id: int,
    quantity_g: float,
    note: str | None,
) -> ShoppingTemplateItemOut:
    from api.ingredients import load_all_curated_meta
    from api import catalog_cache

    curated = load_all_curated_meta()
    info = curated.get(fdc_id)
    if info:
        name = info["simple_name"]
        category = info["category"] or "Other"
    else:
        usda = await _usda_meta_for(conn, [fdc_id])
        if fdc_id not in usda:
            raise HTTPException(404, f"Ingredient {fdc_id} not found")
        name = usda[fdc_id]["name"]
        category = usda[fdc_id]["category"]

    units = catalog_cache.get_units()
    unit = units.get(fdc_id)
    if unit:
        display_qty = _round_up(quantity_g / unit["grams_per_unit"], unit["round_step"])
        display_unit = unit["display_unit"]
    else:
        display_qty = _round_up(quantity_g, 10)
        display_unit = "g"

    return ShoppingTemplateItemOut(
        fdc_id=fdc_id,
        name=name,
        category=category,
        quantity_g=round(quantity_g, 1),
        display_quantity=display_qty,
        display_unit=display_unit,
        note=note,
    )


LINE_KEY_PATTERN = r"^(fdc|food):[0-9]{1,10}$"
_FDC_ID_MAX = 2**31 - 1  # shopping_checks.fdc_id is an integer the tick trigger fills


class ShoppingCheckIn(BaseModel):
    range_key: str = Field(min_length=1, max_length=40)
    key: str = Field(pattern=LINE_KEY_PATTERN, max_length=40)
    checked: bool

    @field_validator("key")
    @classmethod
    def _fdc_id_fits(cls, key: str) -> str:
        source, _, number = key.partition(":")
        if source == "fdc" and int(number) > _FDC_ID_MAX:
            raise ValueError("fdc id out of range")
        return key


async def checked_keys(conn: asyncpg.Connection, range_key: str) -> set[str]:
    rows = await conn.fetch(
        "SELECT line_key FROM hearth.shopping_checks WHERE range_key = $1", range_key
    )
    return {r["line_key"] for r in rows}


@router.get("/checks", response_model=list[str])
async def list_checks(
    range_key: str = Query(..., min_length=1, max_length=40),
    user: CurrentUser = Depends(get_current_user),
):
    """Line keys ticked off on the list for this date range, by anyone in the household."""
    async with user_tx(user) as conn:
        return sorted(await checked_keys(conn, range_key))


@router.put("/checks", status_code=204)
async def set_check(
    body: ShoppingCheckIn,
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    async with user_tx(user) as conn:
        if body.checked:
            await conn.execute(
                """
                INSERT INTO hearth.shopping_checks (household_id, range_key, line_key, checked_by)
                VALUES ($1::uuid, $2, $3, $4::uuid)
                ON CONFLICT (household_id, range_key, line_key)
                DO UPDATE SET checked_by = EXCLUDED.checked_by, checked_at = now()
                """,
                household_id, body.range_key, body.key, user.user_id,
            )
        else:
            await conn.execute(
                "DELETE FROM hearth.shopping_checks WHERE range_key = $1 AND line_key = $2",
                body.range_key, body.key,
            )


@router.get("/template", response_model=list[ShoppingTemplateItemOut])
async def list_template(
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    async with user_tx(user) as conn:
        rows = await conn.fetch(
            "SELECT fdc_id, quantity_g, note FROM hearth.shopping_list_template "
            "WHERE household_id = $1::uuid",
            household_id,
        )
        items = [
            await _template_item_out(conn, r["fdc_id"], float(r["quantity_g"]), r["note"])
            for r in rows
        ]
    items.sort(key=lambda it: (it.category.lower(), it.name.lower()))
    return items


@router.post("/template", response_model=ShoppingTemplateItemOut, status_code=201)
async def upsert_template_item(
    body: ShoppingTemplateItemIn,
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    if body.quantity_g <= 0:
        raise HTTPException(400, "quantity_g must be positive")
    async with user_tx(user) as conn:
        await conn.execute(
            """
            INSERT INTO hearth.shopping_list_template
                (household_id, fdc_id, quantity_g, note)
            VALUES ($1::uuid, $2, $3, $4)
            ON CONFLICT (household_id, fdc_id) DO UPDATE SET
                quantity_g = excluded.quantity_g,
                note = excluded.note,
                updated_at = now()
            """,
            household_id, body.fdc_id, body.quantity_g, body.note,
        )
        return await _template_item_out(conn, body.fdc_id, body.quantity_g, body.note)


@router.put("/template/{fdc_id}", response_model=ShoppingTemplateItemOut)
async def update_template_item(
    fdc_id: int,
    body: ShoppingTemplateItemIn,
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    if body.fdc_id != fdc_id:
        raise HTTPException(400, "fdc_id in path and body must match")
    if body.quantity_g <= 0:
        raise HTTPException(400, "quantity_g must be positive")
    async with user_tx(user) as conn:
        result = await conn.execute(
            "UPDATE hearth.shopping_list_template SET quantity_g = $1, note = $2, "
            "updated_at = now() WHERE household_id = $3::uuid AND fdc_id = $4",
            body.quantity_g, body.note, household_id, fdc_id,
        )
        # asyncpg execute returns "UPDATE n"
        if result.endswith(" 0"):
            raise HTTPException(404, f"Template item {fdc_id} not found")
        return await _template_item_out(conn, fdc_id, body.quantity_g, body.note)


@router.delete("/template/{fdc_id}", status_code=204)
async def delete_template_item(
    fdc_id: int,
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    async with user_tx(user) as conn:
        await conn.execute(
            "DELETE FROM hearth.shopping_list_template "
            "WHERE household_id = $1::uuid AND fdc_id = $2",
            household_id, fdc_id,
        )


@router.get("/ingredient-units")
async def list_ingredient_units():
    """All display-unit overrides keyed by fdc_id (served from in-memory cache)."""
    from api import catalog_cache
    return {
        fdc_id: {
            "display_unit": u["display_unit"],
            "grams_per_unit": u["grams_per_unit"],
            "round_step": u["round_step"],
        }
        for fdc_id, u in catalog_cache.get_units().items()
    }


# ----------------------------------------------------------------------------
# Extras: free-text items for a Mon–Sun week, outside the planned dinners
# ----------------------------------------------------------------------------


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _extra_out(r) -> ShoppingExtraOut:
    return ShoppingExtraOut(
        id=r["id"], week_start=r["week_start"], name=r["name"],
        quantity=r["quantity"], checked=r["checked"],
    )


async def extras_for_range(conn: asyncpg.Connection, start: date, end: date) -> list[ShoppingExtraOut]:
    """Extras of every week the range touches, oldest week first."""
    rows = await conn.fetch(
        "SELECT id::text AS id, week_start, name, quantity, checked "
        "FROM hearth.shopping_extras WHERE week_start BETWEEN $1 AND $2 "
        "ORDER BY week_start, created_at",
        monday_of(start), end,
    )
    return [_extra_out(r) for r in rows]


class ShoppingExtraCheck(BaseModel):
    checked: bool


@router.get("/extras", response_model=list[ShoppingExtraOut])
async def list_extras(
    start: date = Query(...),
    end: date = Query(...),
    user: CurrentUser = Depends(get_current_user),
):
    if end < start:
        raise HTTPException(400, "end must be on or after start")
    async with user_tx(user) as conn:
        return await extras_for_range(conn, start, end)


@router.post("/extras", response_model=list[ShoppingExtraOut], status_code=201)
async def add_extras(
    items: list[ShoppingExtraIn],
    week_of: date = Query(..., description="Any day in the Mon–Sun week the items are for"),
    user: CurrentUser = Depends(get_current_user),
    household_id: str = Depends(get_current_household_id),
):
    if not items:
        raise HTTPException(400, "At least one item required")
    week_start = monday_of(week_of)
    async with user_tx(user) as conn:
        rows = [
            await conn.fetchrow(
                """
                INSERT INTO hearth.shopping_extras
                    (household_id, week_start, name, quantity, created_by)
                VALUES ($1::uuid, $2, $3, $4, $5::uuid)
                RETURNING id::text AS id, week_start, name, quantity, checked
                """,
                household_id, week_start, it.name.strip(),
                (it.quantity or "").strip() or None, user.user_id,
            )
            for it in items
        ]
    return [_extra_out(r) for r in rows]


@router.patch("/extras/{extra_id}", response_model=ShoppingExtraOut)
async def check_extra(
    extra_id: UUID,
    body: ShoppingExtraCheck,
    user: CurrentUser = Depends(get_current_user),
):
    async with user_tx(user) as conn:
        row = await conn.fetchrow(
            "UPDATE hearth.shopping_extras SET checked = $1 WHERE id = $2::uuid "
            "RETURNING id::text AS id, week_start, name, quantity, checked",
            body.checked, str(extra_id),
        )
    if row is None:
        raise HTTPException(404, "Item not found")
    return _extra_out(row)


@router.delete("/extras/{extra_id}", status_code=204)
async def delete_extra(
    extra_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    async with user_tx(user) as conn:
        result = await conn.execute(
            "DELETE FROM hearth.shopping_extras WHERE id = $1::uuid", str(extra_id),
        )
    if result.endswith(" 0"):
        raise HTTPException(404, "Item not found")
