"""End-to-end check of creating a recipe in chat from products, against the
configured database.

    uv run python -m scripts.smoke_create_recipe <user_id>

As <user_id>: proposes a recipe with the agent's tool (one existing product,
one new product on two lines), accepts it through the same executor the chat
card and MCP apply use, and checks what was saved: the recipe and its three
lines, one new product (shared, source custom, created by the user) findable
in the food search, a recipe image scheduled, no recipe-generation model call
and no credit debit. Puts it on a far-past date and reads it on the shopping
list. Edits its lines with the agent's edit tool (swap to a new product,
remove, add) and reads the edit on the shopping list; two failing edits (an op
on a line that's gone, a product insert failing mid-transaction) leave the
recipe unchanged and create no products. Accepts chat cards: an old
recipe.create card ends failed saying to ask again, and two accepts of one card
at once run it once. Then accepts a proposal whose second
new product is out of bounds and
checks nothing of it is left: no recipe, no lines, no products. Deletes
everything it created. Exits 1 on the first failed step.
"""

from __future__ import annotations

import asyncio
import re
import sys
from datetime import date

from api import image_gen, meals, recipe_gen
from api import recipe_lines as rl
from api import recipes as recipes_api
from api import tracking as tr
from api.agent_core import recipe_tools
from api.agent_core import tools as agent_tools
from api.agent_core.context import Proposal, ToolContext
from api.auth import CurrentUser
from api.db import close_pool, init_pool, service_tx, user_tx
from api import pending_actions as pending
from api.pending_actions import execute
from fastapi import HTTPException

DAY = date(2000, 2, 7)
RECIPE_NAME = "Smoke test: nachos från produkter"
BROKEN_RECIPE_NAME = "Smoke test: trasigt recept"
CHIPS_SOURCE_ID = "smoke-create-chips"
NEW_PRODUCT_PREFIX = "Smoke test ny"
DIP = {"name": f"{NEW_PRODUCT_PREFIX} dipmix", "package_g": 22, "kcal_per_100g": 330,
       "protein_per_100g": 8, "carbs_per_100g": 60, "fat_per_100g": 4, "section": "spices"}
EDIT_PRODUCT_PREFIX = f"{NEW_PRODUCT_PREFIX} ändring"
TACO = {"name": f"{NEW_PRODUCT_PREFIX} tacochips", "package_g": 250, "kcal_per_100g": 480,
        "protein_per_100g": 7, "carbs_per_100g": 62, "fat_per_100g": 22, "section": "snacks"}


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
    household_id: str | None = None
    scheduled: list[tuple[str, str, str]] = []
    model_calls: list[str] = []
    real_schedule, real_generate = image_gen.schedule_image, recipe_gen.generate_recipe

    async def no_generation(*args, **kwargs):
        model_calls.append("generate_recipe")
        raise RuntimeError("recipe generation must not run on this path")

    image_gen.schedule_image = lambda *args: scheduled.append(args)
    recipe_gen.generate_recipe = no_generation
    try:
        async with user_tx(user) as conn:
            household_id = await conn.fetchval(
                "SELECT household_id::text FROM public.household_members "
                "WHERE user_id = $1::uuid LIMIT 1", user_id,
            )
        check(household_id is not None, f"user is in household {household_id}")
        ctx = ToolContext(user=user, household_id=household_id, locale="sv")

        async with service_tx() as conn:
            chips = await conn.fetchval(
                "INSERT INTO hearth.foods (source, source_id, name_sv, kcal, servings, default_unit) "
                "VALUES ('custom', $1, 'Smoke test nachochips', 500, $2, 'forp') RETURNING id",
                CHIPS_SOURCE_ID,
                [{"unit": "forp", "label_sv": "förp", "label_en": "pack", "grams": 185},
                 {"unit": "g", "label_sv": "g", "label_en": "g", "grams": 1}],
            )
            debits_before = await conn.fetchval(
                "SELECT count(*) FROM hearth.credit_ledger WHERE household_id = $1::uuid", household_id,
            )

        line = recipe_tools.RecipeLine
        proposal = await recipe_tools.propose_create_recipe(
            ctx, RECIPE_NAME, 4,
            [line(label="1 påse nachochips", amount=1, unit="forp", product=f"custom:{CHIPS_SOURCE_ID}"),
             line(label="1 påse dipmix", amount=1, unit="forp", product=recipe_tools.NewProduct(**DIP)),
             line(label="dipmix till gräddfil", amount=10, unit="g", product=recipe_tools.NewProduct(**DIP))],
            ["Värm chipsen.", "Rör ihop dipmixen."],
        )
        check(isinstance(proposal, Proposal), f"the agent's tool proposes it: {proposal if isinstance(proposal, str) else 'ok'}")
        assert isinstance(proposal, Proposal)
        print("\n".join("        " + s for s in proposal.summary.splitlines()))
        check("- 1 påse nachochips — 1 förp · Smoke test nachochips" in proposal.summary
              and f"- 1 påse dipmix — 1 förp · {DIP['name']} (ny produkt)" in proposal.summary,
              "card lists every line and marks the new product")

        result, created = await execute(proposal.kind, user, proposal.params, "sv")
        recipe_id = created.get("recipe_id")
        check(recipe_id is not None, f"accepting creates the recipe: {result}")

        async with user_tx(user) as conn:
            rows = await conn.fetch(
                f"SELECT {rl.LINE_COLS} FROM hearth.recipe_ingredients WHERE recipe_id = $1::uuid",
                recipe_id,
            )
            new_products = await conn.fetch(
                "SELECT id, source, created_by::text AS created_by, shop_section FROM hearth.foods "
                "WHERE name_sv = $1", DIP["name"],
            )
        check(len(new_products) == 1, f"the new product on two lines is created once: {len(new_products)}")
        dip = new_products[0]
        check((dip["source"], dip["created_by"]) == ("custom", user_id),
              "new product is shared, source custom, created by the user")
        check(dip["shop_section"] == "spices", f"new product keeps the section the chat picked: {dip['shop_section']}")
        saved = sorted((r["label"], r["food_id"], float(r["amount"]), r["unit"]) for r in rows)
        check(saved == [("1 påse dipmix", dip["id"], 1.0, "forp"),
                        ("1 påse nachochips", chips, 1.0, "forp"),
                        ("dipmix till gräddfil", dip["id"], 10.0, "g")],
              f"the recipe has its three product lines: {saved}")

        # (185 g × 500 + 32 g × 330) / 100 / 4 servings = 257.6 kcal
        check(proposal.summary.splitlines()[-1].startswith("Per portion: 258 kcal"),
              f"card ends with kcal per portion: {proposal.summary.splitlines()[-1]}")
        async with user_tx(user) as conn:
            api_out = await recipes_api._build_recipe_out(conn, recipe_id, "sv")
        check(api_out.kcal_per_portion == 258, f"recipe API kcal_per_portion: {api_out.kcal_per_portion}")
        listed = await recipes_api.list_recipes(user=user, household_id=household_id, locale="sv")
        check(any(r.id == recipe_id and r.kcal_per_portion == 258 for r in listed),
              "recipe list API gives the same kcal_per_portion")
        view = await agent_tools.get_recipe(ctx, recipe_id)
        check("Per serving: 258 kcal" in view, "the agent's recipe view shows kcal per portion")

        hits = await tr.search_foods("smoke test ny dipmix", "sv", user)
        check(any(h.food.name == DIP["name"] for h in hits), "the new product is found by the food search")

        check(scheduled == [(recipe_id, RECIPE_NAME, household_id)], f"a recipe image is scheduled: {scheduled}")
        async with service_tx() as conn:
            debits_after = await conn.fetchval(
                "SELECT count(*) FROM hearth.credit_ledger WHERE household_id = $1::uuid", household_id,
            )
        check(not model_calls and debits_after == debits_before,
              f"no recipe-generation call ({model_calls}) and no credit debit ({debits_before} -> {debits_after})")

        async with user_tx(user) as conn:
            await conn.execute(
                "INSERT INTO hearth.meal_plan_entries (household_id, recipe_id, plan_date, slot, portions) "
                "VALUES ($1::uuid, $2::uuid, $3, 'dinner', 4)",
                household_id, recipe_id, DAY,
            )
        out = await meals.shopping_list_for_range(DAY, DAY, False, user=user, household_id=household_id)
        items = {it.key: it for cat in out.categories for it in cat.items}
        dip_line = items.get(f"food:{dip['id']}")
        check(dip_line is not None and rl.shown_amount(dip_line) == "2 förp (40 g)",
              f"shopping list: 22 g + 10 g of dipmix = whole packs: {dip_line and rl.shown_amount(dip_line)}")

        await edit_lines(user, ctx, household_id, recipe_id, chips)
        await accept_cards(user, household_id)

        broken = {"name": BROKEN_RECIPE_NAME, "servings": 4, "meal_type": "dinner", "instructions": [],
                  "lines": [
                      {"label": "ok", "amount": 1, "unit": "forp",
                       "product": {**DIP, "name": f"{NEW_PRODUCT_PREFIX} giltig"}},
                      {"label": "fel", "amount": 1, "unit": "g",
                       "product": {**DIP, "name": f"{NEW_PRODUCT_PREFIX} ogiltig", "kcal_per_100g": 2000}},
                  ]}
        failed = None
        try:
            await execute("recipe.create_from_products", user, broken, "sv")
        except rl.LineError as e:
            failed = str(e)
        check(failed is not None and "kcal_per_100g" in failed, f"one invalid new product fails the accept: {failed}")
        async with service_tx() as conn:
            left_recipes = await conn.fetchval(
                "SELECT count(*) FROM hearth.recipes WHERE name = $1", BROKEN_RECIPE_NAME)
            left_products = await conn.fetchval(
                "SELECT count(*) FROM hearth.foods WHERE name_sv IN ($1, $2)",
                f"{NEW_PRODUCT_PREFIX} giltig", f"{NEW_PRODUCT_PREFIX} ogiltig")
            left_lines = await conn.fetchval(
                "SELECT count(*) FROM hearth.recipe_ingredients ri "
                "LEFT JOIN hearth.recipes r ON r.id = ri.recipe_id WHERE r.id IS NULL")
        check((left_recipes, left_lines, left_products) == (0, 0, 0),
              f"it leaves no recipe, no lines, no products: {left_recipes}, {left_lines}, {left_products}")
    finally:
        image_gen.schedule_image, recipe_gen.generate_recipe = real_schedule, real_generate
        async with service_tx() as conn:
            await conn.execute("DELETE FROM hearth.recipes WHERE name = ANY($1::text[])",
                               [RECIPE_NAME, BROKEN_RECIPE_NAME])
            await conn.execute(
                "DELETE FROM hearth.foods WHERE source = 'custom' "
                "AND (source_id = $1 OR name_sv LIKE $2)", CHIPS_SOURCE_ID, f"{NEW_PRODUCT_PREFIX}%",
            )
            left = await conn.fetchval(
                "SELECT (SELECT count(*) FROM hearth.recipes WHERE name = ANY($1::text[])) "
                "+ (SELECT count(*) FROM hearth.foods WHERE source_id = $2 OR name_sv LIKE $3)",
                [RECIPE_NAME, BROKEN_RECIPE_NAME], CHIPS_SOURCE_ID, f"{NEW_PRODUCT_PREFIX}%",
            )
        print(f"  clean leftover_rows={left}")
        await close_pool()


async def _saved_lines(user: CurrentUser, recipe_id: str) -> list[tuple]:
    async with user_tx(user) as conn:
        rows = await conn.fetch(
            "SELECT id::text, label, food_id, amount, unit FROM hearth.recipe_ingredients "
            "WHERE recipe_id = $1::uuid", recipe_id,
        )
    return sorted(tuple(r) for r in rows)


async def _edit_products() -> int:
    async with service_tx() as conn:
        return await conn.fetchval(
            "SELECT count(*) FROM hearth.foods WHERE name_sv LIKE $1", f"{EDIT_PRODUCT_PREFIX}%")


async def edit_lines(user: CurrentUser, ctx: ToolContext, household_id: str, recipe_id: str,
                     chips: int) -> None:
    """Edit the recipe's lines in chat: swap a line to a new product, remove a
    line, add a line; check the card, what is saved and the shopping list. Then
    two failing edits (an invalid op; a product insert failing mid-transaction)
    leave the recipe unchanged and create no products."""
    view = await agent_tools.get_recipe(ctx, recipe_id)
    ids = dict(re.findall(r"^  - (.+?): .*line_id=([0-9a-f-]{36})\)$", view, re.M))
    check(set(ids) == {"1 påse nachochips", "1 påse dipmix", "dipmix till gräddfil"},
          f"the agent's recipe view gives each line an id: {ids}")

    edit = recipe_tools.LineEdit
    proposal = await recipe_tools.propose_edit_recipe_lines(ctx, recipe_id, [
        edit(op="swap_product", line_id=ids["1 påse nachochips"], product=recipe_tools.NewProduct(**TACO)),
        edit(op="remove", line_id=ids["dipmix till gräddfil"]),
        edit(op="add", label="extra chips", amount=1, unit="forp", product=f"custom:{CHIPS_SOURCE_ID}"),
    ])
    check(isinstance(proposal, Proposal), f"the agent's edit tool proposes it: {proposal if isinstance(proposal, str) else 'ok'}")
    assert isinstance(proposal, Proposal)
    print("\n".join("        " + s for s in proposal.summary.splitlines()))
    # (250 g × 480 + 22 g × 330 + 185 g × 500) / 100 / 4 servings = 549.4 kcal
    check(proposal.summary.splitlines()[1:-1] == [
        f"- Byt produkt: 1 påse nachochips → {TACO['name']} (ny produkt)",
        "- Ta bort: dipmix till gräddfil",
        "- Lägg till: extra chips — 1 förp · Smoke test nachochips",
    ] and proposal.summary.splitlines()[-1].startswith("Per portion: 549 kcal"), "card says each edit in plain words and the new kcal per portion")

    result, _ = await execute(proposal.kind, user, proposal.params, "sv")
    async with service_tx() as conn:
        taco = await conn.fetchval("SELECT id FROM hearth.foods WHERE name_sv = $1", TACO["name"])
        dip = await conn.fetchval("SELECT id FROM hearth.foods WHERE name_sv = $1", DIP["name"])
    check(taco is not None, f"accepting creates the new product: {result}")
    saved = sorted((label, food_id, float(amount), unit) for _, label, food_id, amount, unit
                   in await _saved_lines(user, recipe_id))
    check(saved == [("1 påse dipmix", dip, 1.0, "forp"), ("1 påse nachochips", taco, 1.0, "forp"),
                    ("extra chips", chips, 1.0, "forp")],
          f"the edited lines are saved: {saved}")

    out = await meals.shopping_list_for_range(DAY, DAY, False, user=user, household_id=household_id)
    items = {it.key: rl.shown_amount(it) for cat in out.categories for it in cat.items}
    sections = {it.key: cat.category for cat in out.categories for it in cat.items}
    check(sections.get(f"food:{taco}") == "snacks",
          f"a product the edit created sorts under its picked section: {sections.get(f'food:{taco}')}")
    check((items.get(f"food:{taco}"), items.get(f"food:{chips}"), sum(k.startswith("food:") for k in items))
          == ("1 förp (250 g)", "1 förp (190 g)", 3),
          f"the edit lands on the shopping list: {items}")

    before, products_before = await _saved_lines(user, recipe_id), await _edit_products()
    failed = None
    try:
        await execute("recipe.edit_lines", user, {"recipe_id": recipe_id, "edits": [
            {"op": "add", "label": "ok", "amount": 1, "unit": "forp",
             "product": {**TACO, "name": f"{EDIT_PRODUCT_PREFIX} giltig"}},
            {"op": "set_amount", "line_id": ids["dipmix till gräddfil"], "amount": 2},
        ]}, "sv")
    except rl.LineError as e:
        failed = str(e)
    check(failed is not None and "no line" in failed, f"an op on a line that's gone fails the accept: {failed}")
    check((await _saved_lines(user, recipe_id), await _edit_products()) == (before, products_before),
          "it leaves the recipe unchanged and creates no products")

    real_create, calls = recipe_tools._create_product, []

    async def second_insert_fails(conn, line, user_id):
        calls.append(line.new_product.name)
        if len(calls) == 2:
            await conn.execute("SELECT 1/0")
        return await real_create(conn, line, user_id)

    recipe_tools._create_product = second_insert_fails
    failed = None
    try:
        await execute("recipe.edit_lines", user, {"recipe_id": recipe_id, "edits": [
            {"op": "swap_product", "line_id": ids["1 påse dipmix"],
             "product": {**DIP, "name": f"{EDIT_PRODUCT_PREFIX} första"}},
            {"op": "remove", "line_id": ids["1 påse nachochips"]},
            {"op": "add", "label": "andra", "amount": 1, "unit": "forp",
             "product": {**TACO, "name": f"{EDIT_PRODUCT_PREFIX} andra"}},
        ]}, "sv")
    except Exception as e:  # noqa: BLE001 - the database's own error
        failed = type(e).__name__
    finally:
        recipe_tools._create_product = real_create
    check(failed is not None and len(calls) == 2,
          f"the second new product failing mid-transaction fails the accept: {failed}, {calls}")
    check((await _saved_lines(user, recipe_id), await _edit_products()) == (before, products_before),
          "the first new product, the swap and the removal are rolled back")


async def accept_cards(user: CurrentUser, household_id: str) -> None:
    """The chat card's accept: a card of a kind no longer offered (recipe.create)
    ends failed saying to ask again; two accepts of one card at once run it once."""
    async with user_tx(user) as conn:
        session_id = await conn.fetchval(
            "INSERT INTO hearth.chat_sessions (household_id, title) VALUES ($1::uuid, $2) "
            "RETURNING id::text", household_id, "Smoke test: kort")

    async def card(kind: str) -> str:
        async with user_tx(user) as conn:
            return await conn.fetchval(
                "INSERT INTO hearth.pending_actions (session_id, household_id, kind, summary, params) "
                "VALUES ($1::uuid, $2::uuid, $3, $3, '{}'::jsonb) RETURNING id::text",
                session_id, household_id, kind)

    runs: list[str] = []

    async def counted(user_: CurrentUser, params: dict) -> tuple[str, dict]:
        runs.append("run")
        await asyncio.sleep(0.3)
        return "done", {}

    pending._EXECUTORS["smoke.count"] = counted
    try:
        old = await pending.accept_pending(await card("recipe.create"), locale="sv",
                                           user=user, household_id=household_id)
        check((old.status, old.result) == ("failed", pending.out_of_date_text("sv")),
              f"an old recipe.create card fails saying to ask again: {old.status}, {old.result}")

        pid = await card("smoke.count")
        both = await asyncio.gather(
            *(pending.accept_pending(pid, locale="sv", user=user, household_id=household_id)
              for _ in range(2)),
            return_exceptions=True,
        )
        statuses = [r.status_code if isinstance(r, HTTPException) else getattr(r, "status", repr(r))
                    for r in both]
        async with user_tx(user) as conn:
            final = await conn.fetchval("SELECT status FROM hearth.pending_actions WHERE id = $1::uuid", pid)
        check(len(runs) == 1 and set(statuses) == {"accepted", 409} and final == "accepted",
              f"two accepts of one card at once run it once: runs={len(runs)}, {statuses}, {final}")
    finally:
        del pending._EXECUTORS["smoke.count"]
        async with service_tx() as conn:
            await conn.execute("DELETE FROM hearth.chat_sessions WHERE id = $1::uuid", session_id)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # the card's arrows on a cp1252 console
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
