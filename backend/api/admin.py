"""Admin-only surface, gated to ADMIN_USER_IDS via require_admin.

English-only by design: it's a personal back-office for data otherwise curated
through one-off scripts, so it can be reviewed and fixed with eyes on it.
Recipe translations live here today; ingredient names + aliases land next.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api import catalog_cache
from api.auth import CurrentUser, require_admin
from api.db import get_current_household_id, get_pool, user_tx

# require_admin on the router → every endpoint below 403s for non-admins.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ---- Recipe translations (hearth.recipes.translations jsonb) ----------------

class LocaleContent(BaseModel):
    name: str
    instructions: list[str]


class RecipeTranslationRow(BaseModel):
    id: str
    base_name: str          # the canonical name, shown for reference
    en: LocaleContent
    sv: LocaleContent


@router.get("/recipes", response_model=list[RecipeTranslationRow])
async def list_recipe_translations(
    user: CurrentUser = Depends(require_admin),
    household_id: str = Depends(get_current_household_id),
) -> list[RecipeTranslationRow]:
    """Every recipe in the admin's household with its EN + SV content resolved
    (translations[locale] falling back to the base columns) for side-by-side
    editing."""
    async with user_tx(user) as conn:
        rows = await conn.fetch(
            "SELECT id, name, instructions, translations "
            "FROM hearth.recipes WHERE household_id = $1::uuid ORDER BY name",
            household_id,
        )

    out: list[RecipeTranslationRow] = []
    for r in rows:
        base_name = r["name"]
        base_instr = list(r["instructions"] or [])
        tr = r["translations"] or {}

        def resolve(loc: str) -> LocaleContent:
            entry = tr.get(loc) or {}
            return LocaleContent(
                name=entry.get("name") or base_name,
                instructions=entry.get("instructions") or list(base_instr),
            )

        out.append(RecipeTranslationRow(
            id=str(r["id"]), base_name=base_name, en=resolve("en"), sv=resolve("sv"),
        ))
    return out


class UpdateRecipeTranslations(BaseModel):
    en: LocaleContent
    sv: LocaleContent


@router.put("/recipes/{recipe_id}/translations")
async def update_recipe_translations(
    recipe_id: str,
    body: UpdateRecipeTranslations,
    user: CurrentUser = Depends(require_admin),
    household_id: str = Depends(get_current_household_id),
) -> dict:
    payload = {
        "en": {"name": body.en.name, "instructions": body.en.instructions},
        "sv": {"name": body.sv.name, "instructions": body.sv.instructions},
    }
    async with user_tx(user) as conn:
        res = await conn.execute(
            "UPDATE hearth.recipes SET translations = $1::jsonb "
            "WHERE id = $2::uuid AND household_id = $3::uuid",
            payload, recipe_id, household_id,
        )
    if res.endswith(" 0"):
        raise HTTPException(status_code=404, detail="Recipe not found")
    return {"ok": True}


# ---- Ingredient names: EN (pantry.simple_name) + SV (ingredient_sv_names) ----

class AdminIngredient(BaseModel):
    fdc_id: int
    simple_name: str
    name_sv: str | None
    category: str
    subcategory: str | None


@router.get("/ingredients", response_model=list[AdminIngredient])
async def list_admin_ingredients(
    q: str = "",
    limit: int = 100,
    user: CurrentUser = Depends(require_admin),
) -> list[AdminIngredient]:
    """Curated pantry items with English (simple_name) + Swedish (ingredient_sv_
    names) display names, for side-by-side editing. `q` matches either name.
    Merged (aliased) items are excluded — they live on only as the canonical."""
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT p.fdc_id, p.simple_name, p.category, p.subcategory, s.name_sv
            FROM hearth.pantry_ingredients p
            LEFT JOIN hearth.ingredient_sv_names s ON s.fdc_id = p.fdc_id
            WHERE p.fdc_id NOT IN (SELECT alias_fdc_id FROM hearth.ingredient_aliases)
              AND ($1 = '' OR p.simple_name ILIKE '%' || $1 || '%'
                          OR s.name_sv ILIKE '%' || $1 || '%')
            ORDER BY p.simple_name
            LIMIT $2
            """,
            q.strip(), limit,
        )
    return [
        AdminIngredient(
            fdc_id=r["fdc_id"], simple_name=r["simple_name"], name_sv=r["name_sv"],
            category=r["category"], subcategory=r["subcategory"],
        )
        for r in rows
    ]


class UpdateIngredient(BaseModel):
    simple_name: str
    name_sv: str | None = None
    category: str | None = None
    subcategory: str | None = None


@router.put("/ingredients/{fdc_id}")
async def update_admin_ingredient(
    fdc_id: int,
    body: UpdateIngredient,
    user: CurrentUser = Depends(require_admin),
) -> dict:
    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            res = await conn.execute(
                "UPDATE hearth.pantry_ingredients "
                "SET simple_name = $1, category = COALESCE($2, category), subcategory = $3 "
                "WHERE fdc_id = $4",
                body.simple_name.strip(), body.category, body.subcategory, fdc_id,
            )
            if res.endswith(" 0"):
                raise HTTPException(status_code=404, detail="Ingredient not in pantry")
            sv = (body.name_sv or "").strip()
            if sv:
                await conn.execute(
                    "INSERT INTO hearth.ingredient_sv_names (fdc_id, name_sv) VALUES ($1, $2) "
                    "ON CONFLICT (fdc_id) DO UPDATE SET name_sv = EXCLUDED.name_sv",
                    fdc_id, sv,
                )
            else:
                await conn.execute("DELETE FROM hearth.ingredient_sv_names WHERE fdc_id = $1", fdc_id)
    await catalog_cache.load_all()  # make the edit live without a backend restart
    return {"ok": True}


# ---- Duplicate handling: merge into / out of hearth.ingredient_aliases -------

class MergeIngredient(BaseModel):
    alias_fdc_id: int
    canonical_fdc_id: int


@router.post("/ingredients/merge")
async def merge_ingredient(
    body: MergeIngredient,
    user: CurrentUser = Depends(require_admin),
) -> dict:
    """Make alias_fdc_id an alias of canonical_fdc_id: it drops out of the pantry
    /picker while recipes referencing it resolve to the canonical entry. Used to
    fold near-duplicates ('Avocado' -> 'Avocados') into one."""
    alias_id, canonical_id = body.alias_fdc_id, body.canonical_fdc_id
    if alias_id == canonical_id:
        raise HTTPException(status_code=400, detail="Cannot merge an ingredient into itself")

    pool = get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            # If the chosen canonical is itself already an alias, point at *its*
            # canonical so we never build an alias chain.
            row = await conn.fetchrow(
                "SELECT canonical_fdc_id FROM hearth.ingredient_aliases WHERE alias_fdc_id = $1",
                canonical_id,
            )
            if row:
                canonical_id = row["canonical_fdc_id"]
            if canonical_id == alias_id:
                raise HTTPException(status_code=400, detail="That merge would create a cycle")
            if not await conn.fetchval(
                "SELECT 1 FROM hearth.pantry_ingredients WHERE fdc_id = $1", canonical_id
            ):
                raise HTTPException(status_code=404, detail="Canonical ingredient not in pantry")

            # Collapse any chain: aliases that targeted the soon-to-be-alias now
            # point straight at the new canonical.
            await conn.execute(
                "UPDATE hearth.ingredient_aliases SET canonical_fdc_id = $1 WHERE canonical_fdc_id = $2",
                canonical_id, alias_id,
            )
            await conn.execute(
                "INSERT INTO hearth.ingredient_aliases (alias_fdc_id, canonical_fdc_id) VALUES ($1, $2) "
                "ON CONFLICT (alias_fdc_id) DO UPDATE SET canonical_fdc_id = EXCLUDED.canonical_fdc_id",
                alias_id, canonical_id,
            )
    await catalog_cache.load_all()
    return {"ok": True, "canonical_fdc_id": canonical_id}


class AliasRow(BaseModel):
    alias_fdc_id: int
    alias_name: str | None
    canonical_fdc_id: int
    canonical_name: str | None


@router.get("/aliases", response_model=list[AliasRow])
async def list_aliases(user: CurrentUser = Depends(require_admin)) -> list[AliasRow]:
    """Current merges (alias -> canonical), with names, so they can be reviewed
    and undone from the admin surface."""
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT a.alias_fdc_id, pa.simple_name AS alias_name,
                   a.canonical_fdc_id, pc.simple_name AS canonical_name
            FROM hearth.ingredient_aliases a
            LEFT JOIN hearth.pantry_ingredients pa ON pa.fdc_id = a.alias_fdc_id
            LEFT JOIN hearth.pantry_ingredients pc ON pc.fdc_id = a.canonical_fdc_id
            ORDER BY pc.simple_name NULLS LAST, pa.simple_name NULLS LAST
            """
        )
    return [AliasRow(**dict(r)) for r in rows]


@router.delete("/aliases/{alias_fdc_id}")
async def unmerge_ingredient(alias_fdc_id: int, user: CurrentUser = Depends(require_admin)) -> dict:
    """Undo a merge: the alias becomes a standalone pantry entry again."""
    pool = get_pool()
    async with pool.acquire() as conn:
        res = await conn.execute(
            "DELETE FROM hearth.ingredient_aliases WHERE alias_fdc_id = $1", alias_fdc_id
        )
    if res.endswith(" 0"):
        raise HTTPException(status_code=404, detail="Alias not found")
    await catalog_cache.load_all()
    return {"ok": True}


# ---- Catalog cache reload (after editing ingredient data) -------------------

@router.post("/reload-catalog")
async def reload_catalog(user: CurrentUser = Depends(require_admin)) -> dict:
    """Re-load the in-memory pantry/alias/unit cache from Postgres without a
    backend restart (the cache is loaded once at startup otherwise)."""
    await catalog_cache.load_all()
    return {"ok": True, "pantry": len(catalog_cache.get_pantry())}
