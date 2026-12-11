"""End-to-end check of the shopping list against the configured database.

    uv run python -m scripts.smoke_shopping <user_id>

As <user_id>, on a far-past week so nothing shows up in real weeks: puts a
legacy recipe on the calendar, reads the list through the function the app and
the agent use, ticks its line by key, reads the tick back in the app's and the
agent's list, and deletes everything it created. Exits 1 on the first failed step.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date

from api import catalog_cache, meals
from api import shopping as sh
from api.agent_core import shopping_tools
from api.agent_core.context import ToolContext
from api.auth import CurrentUser
from api.db import close_pool, init_pool, service_tx, user_tx

START, END = date(2000, 1, 3), date(2000, 1, 9)
RANGE_KEY = f"{START.isoformat()}_{END.isoformat()}"
RECIPE_NAME = "Smoke test: shopping list"
# Used only when the database has no USDA foods at all (the throwaway test database).
STAND_IN_FDC = 999_000_001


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
    finally:
        async with service_tx() as conn:
            if recipe_id is not None:
                await conn.execute("DELETE FROM hearth.recipes WHERE id = $1::uuid", recipe_id)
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
                "SELECT count(*) FROM hearth.recipes WHERE name = $1", RECIPE_NAME,
            )
        print(f"  clean recipe={recipe_id} stand_in_food={stand_in} leftover_recipes={left}")
        await close_pool()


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
