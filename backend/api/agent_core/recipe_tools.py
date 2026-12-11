"""Creating a recipe in chat from products, for the shared agent core.

The agent builds the recipe line by line from the food list: an existing
product (a food key from search_foods) or a new product it writes. The proposal
is checked by the shared recipe-line core (`api.recipe_lines`); accepting
creates the new products and the recipe with its lines in one transaction.
No recipe-generation model call and no credit debit on this path.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from api import recipe_lines as rl
from api.agent_core.context import Proposal, ToolContext
from api.agent_core.tools import _is_uuid
from api.auth import CurrentUser
from api.db import user_tx
from api.food_catalog import custom_row, store_food
from api.ingredients import load_all_curated_meta
from api.store_sections import SECTIONS, SectionId

ExecResult = tuple[str, dict[str, str]]


class NewProduct(BaseModel):
    """A product that isn't in the food list yet, as on its label (per 100 g, or
    per 100 ml for drinks); estimate the values when there is no label."""

    name: str
    brand: str | None = None
    package_g: float | None = Field(None, description="Pack size in g (ml for drinks)")
    portion_g: float | None = None
    kcal_per_100g: float
    protein_per_100g: float = 0
    carbs_per_100g: float = 0
    fat_per_100g: float = 0
    is_drink: bool = False
    section: SectionId = Field(description=(
        "The store section the shopping list puts it under: "
        + ", ".join(f"{sid} ({sv})" for sid, sv, _ in SECTIONS)
    ))


class RecipeLine(BaseModel):
    """One recipe line: the recipe's own wording, an amount in one of the
    product's units (forp, st, g …) and the product."""

    label: str = Field(description='The recipe\'s own wording, e.g. "1 påse nachochips"')
    amount: float
    unit: str = Field(description="One of the product's unit codes from search_foods, or g")
    product: str | NewProduct = Field(
        description="A food_key from search_foods (slv:/off:/custom:), or a new product")


def _sv(ctx: ToolContext) -> bool:
    return (ctx.locale or "en").lower().startswith("sv")


async def propose_create_recipe(
    ctx: ToolContext,
    name: str,
    servings: int,
    lines: list[RecipeLine],
    instructions: list[str] | None = None,
    meal_type: str = "dinner",
) -> Proposal | str:
    """PROPOSE saving a new recipe built line by line from products, so the
    shopping list names what the user actually buys. For each ingredient, call
    search_foods with Swedish everyday words ('nachochips', 'riven ost',
    'krossade tomater') and use the food_key of the product that matches what the
    user said; prefer the product the user named (brand, kind, pack). When nothing
    in the list fits, write a new product (name, brand, its pack size in package_g,
    per-100 g values, estimated when there is no label, and the store section the
    shopping list puts it under) instead of substituting a
    different food. A food_key starting with est: is an earlier estimate, not a
    product: write it as a new product. Leave out anything the user says is at
    home. Each line keeps the recipe's own wording as label and an amount in one
    of the product's units (1 forp, 2 st, 300 g). servings is how many portions
    the recipe makes; instructions are the steps; meal_type is breakfast, lunch or
    dinner. The user approves the whole recipe on one card; new products are
    created only when they accept."""
    raws = [ln.model_dump() for ln in lines]
    errors = rl.check_recipe(name, servings, meal_type, instructions)
    async with user_tx(ctx.user) as conn:
        products = await rl.load_products_by_key(conn, rl.product_keys(raws))
    checked, line_errors = rl.check_lines(raws, products)
    errors += line_errors
    if errors:
        return "Error: " + "; ".join(errors)

    n = int(servings)
    head = (f'Skapa receptet "{name}" ({n} portioner):' if _sv(ctx)
            else f'Create the recipe "{name}" ({n} servings):')
    return Proposal(
        kind="recipe.create_from_products",
        summary=rl.recipe_card(head, checked, rl.portion_text(rl.proposed_nutrition(checked, n), _sv(ctx))),
        params={
            "name": name.strip(), "servings": n, "meal_type": meal_type,
            "instructions": [s.strip() for s in instructions or [] if s.strip()],
            "lines": raws,
        },
    )


async def _create_product(conn, line: rl.ProposedLine, user_id: str) -> int:
    """The tracker's create-product (shared, source custom, created by the user)
    with the line's store section, on this transaction's connection: the food
    list is writable only as the service role, so switch to it and back."""
    await conn.execute("SET LOCAL role = 'service_role'")
    row = await store_food(conn, "custom", custom_row(line.new_product), created_by=user_id)
    food_id = await conn.fetchval(
        "UPDATE hearth.foods SET shop_section = $2 WHERE source = 'custom' AND source_id = $1 "
        "RETURNING id",
        row["source_id"], line.section,
    )
    await conn.execute("SET LOCAL role = 'authenticated'")
    return food_id


async def save_recipe(user: CurrentUser, p: dict) -> tuple[str, str, str]:
    """New products, then the recipe and its lines, in one transaction: any
    failing line rolls back everything. Returns (recipe_id, name, household_id)."""
    raws = p["lines"]
    errors = rl.check_recipe(p["name"], p["servings"], p.get("meal_type"), p.get("instructions"))
    if not raws:
        errors.append("a recipe needs at least one line")
    if errors:
        raise rl.LineError("; ".join(errors))

    async with user_tx(user) as conn:
        household_id = await conn.fetchval(
            "SELECT household_id::text FROM public.household_members "
            "WHERE user_id = $1::uuid LIMIT 1", user.user_id,
        )
        if household_id is None:
            raise rl.LineError("Could not determine household.")
        products = await rl.load_products_by_key(conn, rl.product_keys(raws))
        created: dict[str, int] = {}  # the same new product on two lines is made once
        rows = []
        for i, raw in enumerate(raws, 1):
            try:
                line = rl.check_line(raw, products)
            except rl.LineError as e:
                raise rl.LineError(f"line {i} ({raw.get('label') or '?'}): {e}") from None
            food_id = line.food_id
            if line.new_product is not None:
                same = json.dumps(raw["product"], sort_keys=True)
                if same not in created:
                    created[same] = await _create_product(conn, line, user.user_id)
                food_id = created[same]
            rows.append((food_id, line.amount, line.unit, line.label))

        recipe_id = await conn.fetchval(
            """
            INSERT INTO hearth.recipes (household_id, name, instructions, servings, meal_type)
            VALUES ($1::uuid, $2, $3::jsonb, $4, $5)
            RETURNING id::text
            """,
            household_id, p["name"], p.get("instructions") or [], int(p["servings"]),
            p.get("meal_type"),
        )
        await conn.executemany(
            "INSERT INTO hearth.recipe_ingredients (recipe_id, food_id, amount, unit, label) "
            "VALUES ($1::uuid, $2, $3, $4, $5)",
            [(recipe_id, *r) for r in rows],
        )
    return recipe_id, p["name"], household_id


async def _exec_create_recipe(user: CurrentUser, p: dict) -> ExecResult:
    from api.image_gen import schedule_image

    recipe_id, name, household_id = await save_recipe(user, p)
    schedule_image(recipe_id, name, household_id)
    return (f"Created '{name}' with {len(p['lines'])} lines.", {"recipe_id": recipe_id})


class LineEdit(BaseModel):
    """One change to a recipe's lines. line_id is from get_recipe."""

    op: Literal["swap_product", "set_amount", "set_label", "remove", "add"]
    line_id: str | None = Field(None, description="The line to change (all ops but add)")
    product: str | NewProduct | None = Field(
        None, description="swap_product/add: a food_key from search_foods, or a new product")
    amount: float | None = Field(None, description="set_amount/add; optional on swap_product")
    unit: str | None = Field(
        None, description="One of the product's unit codes, or g; set_amount/add, optional on swap_product")
    label: str | None = Field(None, description="set_label/add: the recipe's own wording")


async def _load_edit(conn, recipe_id: str, ops: list[dict], lock: bool = False):
    """The recipe row, its lines (with ids) and the products both name."""
    recipe = await conn.fetchrow(
        "SELECT id::text AS id, name, servings FROM hearth.recipes WHERE id = $1::uuid"
        + (" FOR UPDATE" if lock else ""), recipe_id,
    )
    if recipe is None:
        return None, [], {}, {}
    rows = await conn.fetch(
        f"SELECT id::text AS line_id, {rl.LINE_COLS} FROM hearth.recipe_ingredients "
        "WHERE recipe_id = $1::uuid ORDER BY id", recipe_id,
    )
    lines = [rl.line_from_row(r) for r in rows]
    by_id = await rl.load_products(conn, [ln.food_id for ln in lines])
    by_key = await rl.load_products_by_key(conn, rl.edit_product_keys(ops))
    return recipe, lines, by_id, by_key


def _legacy_names() -> dict[int, str]:
    return {fid: info["simple_name"] for fid, info in load_all_curated_meta().items()}


async def propose_edit_recipe_lines(
    ctx: ToolContext, recipe_id: str, edits: list[LineEdit],
) -> Proposal | str:
    """PROPOSE fixing a saved recipe's lines without regenerating it: swap a
    line's product (swap_product, optionally with a new amount and unit), change
    its amount or unit (set_amount), change its wording (set_label), remove a
    line (remove), or add a line (add: label, amount, unit, product, the same as
    a propose_create_recipe line). Call get_recipe first and use its line_id for
    each line. Pick products with search_foods (Swedish everyday words); when
    nothing fits, write a new product instead of substituting a different food;
    an est: food key is not a product. Only product lines can be swapped or set;
    a legacy (USDA) line can only be removed. The user approves every change on
    one card and they are applied together."""
    if not _is_uuid(recipe_id):
        return f"Error: invalid recipe id {recipe_id!r}; use an id from search_recipes"
    ops = [e.model_dump(exclude_none=True) for e in edits]
    async with user_tx(ctx.user) as conn:
        recipe, lines, by_id, by_key = await _load_edit(conn, recipe_id, ops)
    if recipe is None:
        return f"Error: recipe {recipe_id} not found"
    sv = _sv(ctx)
    result, errors = rl.apply_edits(lines, ops, by_id, by_key, _legacy_names(), sv)
    if errors:
        return "Error: " + "; ".join(errors)

    n = recipe["servings"] or 4
    head = (f'Ändra receptet "{recipe["name"]}" ({n} portioner):' if sv
            else f'Edit the recipe "{recipe["name"]}" ({n} servings):')
    return Proposal(
        kind="recipe.edit_lines",
        summary=result.card(head, n, sv),
        params={"recipe_id": recipe_id, "edits": ops},
    )


async def save_line_edits(user: CurrentUser, p: dict) -> str:
    """The edits checked against the recipe as it is now, then new products,
    changed, removed and added lines in one transaction: any failure rolls back
    everything. Returns the recipe's name."""
    ops = p["edits"]
    async with user_tx(user) as conn:
        recipe, lines, by_id, by_key = await _load_edit(conn, p["recipe_id"], ops, lock=True)
        if recipe is None:
            raise rl.LineError(f"recipe {p['recipe_id']} not found")
        result, errors = rl.apply_edits(lines, ops, by_id, by_key, {}, sv=False)
        if errors:
            raise rl.LineError("; ".join(errors))

        created: dict[str, int] = {}  # the same new product on two lines is made once

        async def food_id(line: rl.ProposedLine) -> int:
            if line.new_product is None:
                assert line.food_id is not None
                return line.food_id
            same = line.new_product.model_dump_json()
            if same not in created:
                created[same] = await _create_product(conn, line, user.user_id)
            return created[same]

        for e in result.changed:
            assert e.line is not None
            await conn.execute(
                "UPDATE hearth.recipe_ingredients SET food_id = $2, amount = $3, unit = $4, label = $5 "
                "WHERE id = $1::uuid",
                e.id, await food_id(e.line), e.line.amount, e.line.unit, e.line.label,
            )
        if result.removed_ids:
            await conn.execute(
                "DELETE FROM hearth.recipe_ingredients WHERE id = ANY($1::uuid[])", result.removed_ids,
            )
        for line in result.added:
            await conn.execute(
                "INSERT INTO hearth.recipe_ingredients (recipe_id, food_id, amount, unit, label) "
                "VALUES ($1::uuid, $2, $3, $4, $5)",
                p["recipe_id"], await food_id(line), line.amount, line.unit, line.label,
            )
        await conn.execute("UPDATE hearth.recipes SET updated_at = now() WHERE id = $1::uuid", p["recipe_id"])
    return recipe["name"]


async def _exec_edit_lines(user: CurrentUser, p: dict) -> ExecResult:
    name = await save_line_edits(user, p)
    return (f"Edited '{name}': {len(p['edits'])} changes.", {"recipe_id": p["recipe_id"]})


RECIPE_EXECUTORS = {
    "recipe.create_from_products": _exec_create_recipe,
    "recipe.edit_lines": _exec_edit_lines,
}

READ_TOOLS: list = []

WRITE_TOOLS = [propose_create_recipe, propose_edit_recipe_lines]
