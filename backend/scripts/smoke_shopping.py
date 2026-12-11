"""End-to-end check of the shopping list against the configured database.

    uv run python -m scripts.smoke_shopping <user_id>

As <user_id>, on a far-past week so nothing shows up in real weeks: puts a
legacy recipe on the calendar, reads the list through the function the app and
the agent use, ticks its line by key, reads the tick back in the app's and the
agent's list. Then makes two test products and a recipe of product lines (two
lines of one product), checks the table takes product and legacy lines but
rejects a line that is neither (or both), and reads the product lines back on
the list (whole packs, pieces, keys, ticks), in the recipe API, the agent's
recipe view and the account export. Deletes everything it created. Exits 1 on
the first failed step.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date

import asyncpg

from api import catalog_cache, meals, recipes
from api import recipe_lines as rl
from api import shopping as sh
from api.accounts import export_account
from api.agent_core import shopping_tools, tools
from api.agent_core.context import ToolContext
from api.auth import CurrentUser
from api.db import close_pool, init_pool, service_tx, user_tx

START, END = date(2000, 1, 3), date(2000, 1, 9)
RANGE_KEY = f"{START.isoformat()}_{END.isoformat()}"
RECIPE_NAME = "Smoke test: shopping list"
# Used only when the database has no USDA foods at all (the throwaway test database).
STAND_IN_FDC = 999_000_001
PRODUCT_RECIPE_NAME = "Smoke test: product lines"
PRODUCT_SOURCE_IDS = ["smoke-test-cheese", "smoke-test-cucumber"]


def _servings(**units: float) -> list[dict]:
    return [{"unit": u, "label_sv": u, "label_en": u, "grams": g} for u, g in {**units, "g": 1}.items()]


class Fail(Exception):
    pass


def check(cond: bool, what: str) -> None:
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        raise Fail(what)


async def run(user_id: str) -> None:
    user = CurrentUser(user_id=user_id, email=None, raw_token="",
                       claims={"sub": user_id, "role": "authenticated"})
    await init_pool()
    await catalog_cache.load_all()
    household_id: str | None = None
    recipe_id: str | None = None
    stand_in = False
    fdc_id: int | None = None
    try:
        async with user_tx(user) as conn:
            household_id = await conn.fetchval(
                "SELECT household_id::text FROM public.household_members "
                "WHERE user_id = $1::uuid LIMIT 1", user_id,
            )
        check(household_id is not None, f"user is in household {household_id}")

        async with service_tx() as conn:
            fdc_id = await conn.fetchval("SELECT min(fdc_id) FROM hearth.usda_ingredients")
            if fdc_id is None:
                await conn.execute(
                    "INSERT INTO hearth.usda_ingredients (fdc_id, description, food_group) "
                    "VALUES ($1, 'Smoke test food', 'Vegetables and Vegetable Products')",
                    STAND_IN_FDC,
                )
                fdc_id, stand_in = STAND_IN_FDC, True
        line_key = sh.legacy_line_key(catalog_cache.resolve_fdc_id(fdc_id))

        async with user_tx(user) as conn:
            recipe_id = await conn.fetchval(
                "INSERT INTO hearth.recipes (household_id, name, servings) "
                "VALUES ($1::uuid, $2, 4) RETURNING id::text",
                household_id, RECIPE_NAME,
            )
            await conn.execute(
                "INSERT INTO hearth.recipe_ingredients (recipe_id, fdc_id, quantity_g) "
                "VALUES ($1::uuid, $2, 400)",
                recipe_id, fdc_id,
            )
            await conn.execute(
                "INSERT INTO hearth.meal_plan_entries (household_id, recipe_id, plan_date, slot, portions) "
                "VALUES ($1::uuid, $2::uuid, $3, 'dinner', 2)",
                household_id, recipe_id, START,
            )
        check(True, f"legacy recipe (fdc {fdc_id}, 400 g, 4 servings) on the calendar {START}, 2 portions")

        out = await meals.shopping_list_for_range(
            START, END, False, user=user, household_id=household_id,
        )
        items = [it for cat in out.categories for it in cat.items]
        line = next((it for it in items if it.key == line_key), None)
        check(line is not None, f"list has a line keyed {line_key}")
        assert line is not None
        check(line.fdc_id == catalog_cache.resolve_fdc_id(fdc_id), f"line keeps fdc_id {line.fdc_id}")
        check(line.food_id is None, "legacy line has no food_id")
        check(abs(line.quantity_g - 200) < 0.01, f"scaled to 2 of 4 portions: {line.quantity_g} g")

        await sh.set_check(sh.ShoppingCheckIn(range_key=RANGE_KEY, key=line_key, checked=True),
                           user=user, household_id=household_id)
        ticked = await sh.list_checks(range_key=RANGE_KEY, user=user)
        check(line_key in ticked, f"tick by key reads back in the app: {ticked}")

        ctx = ToolContext(user=user, household_id=household_id)
        text = await shopping_tools.get_shopping_list(ctx, START.isoformat(), END.isoformat())
        check(f"[x] {line.name}" in text, f"agent's list shows '{line.name}' ticked")

        await sh.set_check(sh.ShoppingCheckIn(range_key=RANGE_KEY, key=line_key, checked=False),
                           user=user, household_id=household_id)
        ticked = await sh.list_checks(range_key=RANGE_KEY, user=user)
        check(line_key not in ticked, "untick by key clears it")

        await product_lines(user, household_id, fdc_id)
    finally:
        async with service_tx() as conn:
            if recipe_id is not None:
                await conn.execute("DELETE FROM hearth.recipes WHERE id = $1::uuid", recipe_id)
            await conn.execute("DELETE FROM hearth.recipes WHERE name = $1", PRODUCT_RECIPE_NAME)
            await conn.execute(
                "DELETE FROM hearth.foods WHERE source = 'custom' AND source_id = ANY($1::text[])",
                PRODUCT_SOURCE_IDS,
            )
            left_products = await conn.fetchval(
                "SELECT count(*) FROM hearth.foods WHERE source = 'custom' AND source_id = ANY($1::text[])",
                PRODUCT_SOURCE_IDS,
            )
            if household_id is not None:
                await conn.execute(
                    "DELETE FROM hearth.shopping_checks WHERE household_id = $1::uuid AND range_key = $2",
                    household_id, RANGE_KEY,
                )
            if stand_in:
                await conn.execute(
                    "DELETE FROM hearth.usda_ingredients WHERE fdc_id = $1", STAND_IN_FDC,
                )
            left = await conn.fetchval(
                "SELECT count(*) FROM hearth.recipes WHERE name = ANY($1::text[])",
                [RECIPE_NAME, PRODUCT_RECIPE_NAME],
            )
        print(f"  clean recipe={recipe_id} stand_in_food={stand_in} leftover_recipes={left} "
              f"leftover_products={left_products}")
        await close_pool()


async def product_lines(user: CurrentUser, household_id: str, fdc_id: int) -> None:
    """Product lines from the table to every reader, on the same far-past week."""
    async with service_tx() as conn:
        cheese = await conn.fetchval(
            "INSERT INTO hearth.foods (source, source_id, name_sv, food_group, kcal, servings, default_unit) "
            "VALUES ('custom', $1, 'Smoke test riven ost', 'Färskost', 350, $2, 'forp') RETURNING id",
            PRODUCT_SOURCE_IDS[0], _servings(forp=300),
        )
        cucumber = await conn.fetchval(
            "INSERT INTO hearth.foods (source, source_id, name_sv, shop_section, kcal, servings, default_unit) "
            "VALUES ('custom', $1, 'Smoke test gurka', 'produce', 12, $2, 'st') RETURNING id",
            PRODUCT_SOURCE_IDS[1], _servings(st=350),
        )

    async with user_tx(user) as conn:
        recipe_id = await conn.fetchval(
            "INSERT INTO hearth.recipes (household_id, name, servings) "
            "VALUES ($1::uuid, $2, 2) RETURNING id::text",
            household_id, PRODUCT_RECIPE_NAME,
        )
        product = ("INSERT INTO hearth.recipe_ingredients (recipe_id, food_id, amount, unit, label) "
                   "VALUES ($1::uuid, $2, $3, $4, $5)")
        await conn.execute(product, recipe_id, cheese, 1, "forp", "1 påse riven ost")
        await conn.execute(product, recipe_id, cheese, 100, "g", "ost till nachos")
        await conn.execute(product, recipe_id, cucumber, 3, "st", "3 gurkor")
        legacy = "INSERT INTO hearth.recipe_ingredients (recipe_id, fdc_id, quantity_g) VALUES ($1::uuid, $2, $3)"
        await conn.execute(legacy, recipe_id, fdc_id, 50)
        await conn.execute(legacy, recipe_id, fdc_id, 70)
    check(True, "table takes product lines, two lines of one product, two legacy lines of one food")

    for what, cols, vals in (
        ("a line that is neither", "label", ("bara text",)),
        ("a product line without a unit", "food_id, amount", (cheese, 1)),
        ("a line that is both", "food_id, amount, unit, fdc_id, quantity_g", (cheese, 1, "g", fdc_id, 1)),
    ):
        rejected = False
        try:
            async with user_tx(user) as conn:
                marks = ", ".join(f"${i + 2}" for i in range(len(vals)))
                await conn.execute(
                    f"INSERT INTO hearth.recipe_ingredients (recipe_id, {cols}) VALUES ($1::uuid, {marks})",
                    recipe_id, *vals,
                )
        except asyncpg.CheckViolationError:
            rejected = True
        check(rejected, f"table rejects {what}")

    async with user_tx(user) as conn:
        await conn.execute(
            "INSERT INTO hearth.meal_plan_entries (household_id, recipe_id, plan_date, slot, portions) "
            "VALUES ($1::uuid, $2::uuid, $3, 'dinner', 4)",
            household_id, recipe_id, END,
        )
    check(True, f"product-line recipe (2 servings) on the calendar {END}, 4 portions")

    out = await meals.shopping_list_for_range(START, END, False, user=user, household_id=household_id)
    items = {it.key: it for cat in out.categories for it in cat.items}
    cheese_line, cucumber_line = items.get(f"food:{cheese}"), items.get(f"food:{cucumber}")
    check(cheese_line is not None and cucumber_line is not None, "list has one line per product, keyed food:<id>")
    assert cheese_line is not None and cucumber_line is not None
    check((cheese_line.name, cheese_line.food_id, cheese_line.fdc_id) == ("Smoke test riven ost", cheese, None),
          f"product line names the product and has no USDA food: {cheese_line.name}")
    check(rl.shown_amount(cheese_line) == "3 förp (800 g)",
          f"(1 förp + 100 g) x 4/2 portions = whole packs: {rl.shown_amount(cheese_line)}")
    check(cheese_line.category == "cheese", f"section from the food group: {cheese_line.category}")
    check((rl.shown_amount(cucumber_line), cucumber_line.category) == ("6 st (2100 g)", "produce"),
          f"no pack -> whole pieces, saved section kept: {rl.shown_amount(cucumber_line)}, {cucumber_line.category}")
    order = [cat.category for cat in out.categories]
    check(order.index("produce") < order.index("cheese"), f"sections in walking order: {order}")
    legacy_line = items.get(sh.legacy_line_key(catalog_cache.resolve_fdc_id(fdc_id)))
    check(legacy_line is not None and abs(legacy_line.quantity_g - (200 + 240)) < 0.01,
          f"legacy lines still sum by USDA food beside them: {legacy_line and legacy_line.quantity_g} g")

    key = f"food:{cheese}"
    await sh.set_check(sh.ShoppingCheckIn(range_key=RANGE_KEY, key=key, checked=True),
                       user=user, household_id=household_id)
    check(key in await sh.list_checks(range_key=RANGE_KEY, user=user), f"product line ticks by {key}")
    ctx = ToolContext(user=user, household_id=household_id)
    text = await shopping_tools.get_shopping_list(ctx, START.isoformat(), END.isoformat())
    check("[x] Smoke test riven ost — 3 förp (800 g)" in text, "agent's list shows the product line ticked")
    check("[ ] Smoke test gurka — 6 st (2100 g)" in text, "agent's list shows the pieces line")
    check("\nOst:" in text and "\nFrukt & grönt:" in text, "agent's list names the sections in Swedish")

    async with user_tx(user) as conn:
        api_out = await recipes._build_recipe_out(conn, recipe_id)
    shown = sorted((i.label, i.amount, i.unit, i.food_id, i.ingredient_name, i.quantity_g)
                   for i in api_out.ingredients if i.food_id is not None)
    check(shown == [("1 påse riven ost", 1, "forp", cheese, "Smoke test riven ost", 300),
                    ("3 gurkor", 3, "st", cucumber, "Smoke test gurka", 1050),
                    ("ost till nachos", 100, "g", cheese, "Smoke test riven ost", 100)],
          f"recipe API returns the product lines: {shown}")
    check(sum(1 for i in api_out.ingredients if i.fdc_id == fdc_id) == 2, "recipe API keeps both legacy lines")
    check(api_out.kcal_per_portion is None,
          f"a recipe with legacy lines has no kcal_per_portion: {api_out.kcal_per_portion}")

    view = await tools.get_recipe(ctx, recipe_id)
    check("  - 1 påse riven ost: 1 forp · Smoke test riven ost (food_id=" in view,
          "agent's recipe view shows label, amount, unit and product")

    bundle = await export_account(user)
    exported = [r for r in bundle["recipe_ingredients"] if str(r["recipe_id"]) == recipe_id]
    check(any(r["food_id"] == cheese and r["label"] == "1 påse riven ost" and r["unit"] == "forp"
              for r in exported), "account export includes the product line columns")


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    try:
        asyncio.run(run(sys.argv[1]))
    except Fail as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
    print("smoke passed")


if __name__ == "__main__":
    main()
