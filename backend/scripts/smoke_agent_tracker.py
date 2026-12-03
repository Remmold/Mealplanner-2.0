"""End-to-end check of the agent's calorie-tracker tools against the database.

    uv run python -m scripts.smoke_agent_tracker <user_id>

Runs the shared-core tools as <user_id> (the same functions the MCP server and
the in-app chat call) and applies each proposal through pending_actions.execute
(what MCP's apply_proposals and the chat's Accept button run). Works on a
far-past date and deletes everything it creates; the goal update re-saves the
current values unchanged. Exits 1 on the first failed step.
"""

from __future__ import annotations

import asyncio
import re
import sys
from datetime import date

from api.agent_core import tracking_tools as t
from api.agent_core.context import Proposal, ToolContext
from api.auth import CurrentUser
from api.db import close_pool, init_pool, service_tx, user_tx
from api.pending_actions import execute

DAY = "2000-01-01"
TEST_DAY = date.fromisoformat(DAY)
CUSTOM_CODE = "0000000000048"


class Fail(Exception):
    pass


def check(cond: bool, what: str) -> None:
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        raise Fail(what)


async def apply(res: Proposal | str, what: str) -> dict:
    check(isinstance(res, Proposal), f"propose {what}: {res.summary if isinstance(res, Proposal) else res}")
    msg, created = await execute(res.kind, ctx.user, res.params)
    check(not msg.lower().startswith(("unknown", "apply failed")), f"apply {what}: {msg}")
    return created


async def run(user_id: str) -> None:
    global ctx
    user = CurrentUser(user_id=user_id, email=None, raw_token="",
                       claims={"sub": user_id, "role": "authenticated"})
    async with user_tx(user) as conn:
        hid = await conn.fetchval(
            "SELECT household_id::text FROM public.household_members WHERE user_id = $1::uuid", user_id)
    ctx = ToolContext(user=user, household_id=hid or "")
    try:
        found = await t.search_foods(ctx, "knäckebröd")
        key = re.search(r"food_key=(\S+)", found).group(1)
        check("units: st" in found.split("\n")[0], f"search_foods finds {key} with its units")

        created = await apply(await t.propose_log_foods(ctx, "breakfast", [
            t.FoodLogItem(food_key=key, amount=2, unit="st"),
            t.FoodLogItem(name="Smoke-ost", amount=2, unit="skiva", grams_per_unit=10,
                          kcal_per_100g=350, protein_per_100g=27, carbs_per_100g=0, fat_per_100g=27),
        ], day=DAY), "log a catalogue food + an estimate")
        ids = created["entry_ids"].split(",")
        day = await t.get_food_day(ctx, DAY)
        check(all(f"entry_id={i}" in day for i in ids) and "Smoke-ost" in day,
              "get_food_day lists both foods with entry_ids")

        before = re.search(rf"entry_id={ids[0]} .*\| (\d+) kcal", day).group(1)
        await apply(await t.propose_update_food_entry(ctx, ids[0], amount=4, slot="lunch"),
                    "change amount 2 → 4 st and move to lunch")
        day = await t.get_food_day(ctx, DAY)
        after = re.search(rf"entry_id={ids[0]} .*\| (\d+) kcal", day).group(1)
        check(abs(int(after) - 2 * int(before)) <= 1, f"kcal doubled ({before} → {after})")

        bad = await t.propose_log_foods(ctx, "breakfast", [t.FoodLogItem(food_key=key, amount=1, unit="dl")], DAY)
        check(isinstance(bad, str) and "no unit 'dl'" in bad, "a unit the food doesn't have is refused")

        cheese = "est:smoke-ost"
        await apply(await t.propose_edit_food(ctx, cheese, name="Smoke-ost lagrad", unit="bit", grams_per_unit=20),
                    "rename the estimate and add 1 bit = 20 g")
        line = next(x for x in (await t.get_food_day(ctx, DAY)).splitlines() if f"entry_id={ids[1]}" in x)
        check("Smoke-ost lagrad" in line and "1 piece (20 g)" in line and "| 70 kcal" in line,
              f"renamed, now 1 bit, same kcal: {line.strip()}")
        check(isinstance(await t.propose_edit_food(ctx, cheese, unit="skiva", grams_per_unit=900), str),
              "an implausible slice weight is refused")
        check("Smoke-ost lagrad" in await t.get_recent_foods(ctx), "recents offer the renamed food")
        check(isinstance(await t.propose_delete_food_entry(ctx, "nope"), str), "unknown entry_id is refused")

        created = await apply(await t.propose_quick_kcal(ctx, "snack", 123, "Smoke", DAY), "quick 123 kcal")
        ids.append(created["entry_ids"])

        await apply(await t.propose_favorite_food(ctx, key), "favourite")
        check(key in await t.get_favorite_foods(ctx), "get_favorite_foods lists it")
        await apply(await t.propose_unfavorite_food(ctx, key), "unfavourite")
        check(key not in await t.get_favorite_foods(ctx), "and it's gone again")
        check(key in await t.get_recent_foods(ctx), "get_recent_foods includes the logged food")

        await apply(await t.propose_create_product(
            ctx, "Smoke-produkt", 400, 5, 60, 15, barcode=CUSTOM_CODE, package_size=45), "own product")
        check("Smoke-produkt" in await t.lookup_barcode(ctx, CUSTOM_CODE), "lookup_barcode finds it")
        check("isn't in Open Food Facts" in await t.lookup_barcode(ctx, "0000000000000"),
              "an unknown barcode says so")

        await apply(await t.propose_log_weight(ctx, 120, DAY), "weigh-in 120 kg")
        # get_weights only looks back two years (like the app), so read the far-past row directly.
        async with user_tx(user) as conn:
            w = await conn.fetchval("SELECT weight_kg FROM hearth.weight_log WHERE logged_on = $1", TEST_DAY)
        check(w is not None and float(w) == 120, "the weigh-in is stored")
        check("No weigh-ins" in await t.get_weights(ctx, 30) or "kg" in await t.get_weights(ctx, 30),
              "get_weights answers")
        await apply(await t.propose_delete_weight(ctx, DAY), "remove that weigh-in")

        goal = await t.get_goal(ctx)
        check("daily target" in goal, "get_goal shows the targets")
        check("Would be" in await t.preview_goal(ctx, weekly_loss_kg=1), "preview_goal calculates")
        target = re.search(r"daily target (\d+)", goal).group(1)
        await apply(await t.propose_update_goal(ctx), "re-save the goal unchanged")
        check(f"daily target {target}" in await t.get_goal(ctx), "goal unchanged after re-save")
        check("kcal per day" in await t.get_food_week(ctx, DAY, DAY), "get_food_week works")

        journey = await t.get_journey(ctx)
        check(journey.startswith(("Start ", "No weigh-ins")), f"get_journey answers: {journey.splitlines()[0]}")
        week = await t.get_week_budget(ctx)
        check(week.startswith("Week ") and len(week.splitlines()) >= 8,
              f"get_week_budget answers: {week.splitlines()[0]}")
        check((await t.get_kcal_history(ctx, 4)).count("Week of ") == 4, "get_kcal_history covers 4 weeks")
        original_adjust = int(re.search(r"burn_calibration_kcal=([+-]\d+)", goal).group(1))
        try:
            await apply(await t.propose_set_calibration(ctx, original_adjust + 100), "calibration +100")
            calibrated = await t.get_goal(ctx)
            new_target = int(re.search(r"daily target (\d+)", calibrated).group(1))
            check(new_target == int(target) + 100,
                  f"a +100 kcal burn calibration raises the target by 100 ({target} → {new_target})")
        finally:
            await apply(await t.propose_set_calibration(ctx, original_adjust), "restore the calibration")
        check(f"daily target {target}" in await t.get_goal(ctx), "target back to where it was")
        async with service_tx() as conn:
            pace_before = await conn.fetchval(
                "SELECT day_pace FROM hearth.body_profiles WHERE user_id = $1::uuid", user_id)
        try:
            await apply(await t.propose_set_day_pace(ctx, lunch_start="12:00", lunch_end="13:00"),
                        "day pace on, lunch 12–13")
            async with service_tx() as conn:
                pace = await conn.fetchval(
                    "SELECT day_pace FROM hearth.body_profiles WHERE user_id = $1::uuid", user_id)
            check(pace["enabled"] and pace["lunch_start"] == "12:00", "the day pace is stored")
            await apply(await t.propose_update_goal(ctx), "re-save the goal with pace on")
            async with service_tx() as conn:
                again = await conn.fetchval(
                    "SELECT day_pace FROM hearth.body_profiles WHERE user_id = $1::uuid", user_id)
            check(again == pace, "saving the goal keeps the day pace")
            check("Day pace (" in await t.get_food_day(ctx), "get_food_day (today) reports the pace")
            check("Day pace (" not in await t.get_food_day(ctx, DAY), "…and not on other days")
            check(isinstance(await t.propose_set_day_pace(ctx, lunch_start="14:00"), str),
                  "a lunch window ending before it starts is refused")
        finally:
            async with service_tx() as conn:
                await conn.execute("UPDATE hearth.body_profiles SET day_pace = $2 WHERE user_id = $1::uuid",
                                   user_id, pace_before)
        for name, fn in (("accept", t.propose_accept_checkin), ("dismiss", t.propose_dismiss_checkin)):
            res = await fn(ctx)
            check(isinstance(res, (Proposal, str)), f"propose_{name}_checkin answers (not applied): "
                  f"{res.summary if isinstance(res, Proposal) else res}")

        for i in ids:
            await apply(await t.propose_delete_food_entry(ctx, i), f"remove entry {i[:8]}")
        check("entry_id=" not in await t.get_food_day(ctx, DAY), "the test day is empty again")
    finally:
        async with service_tx() as conn:
            await conn.execute("DELETE FROM hearth.food_log WHERE user_id = $1::uuid AND eaten_on = $2",
                               user_id, TEST_DAY)
            await conn.execute("DELETE FROM hearth.weight_log WHERE user_id = $1::uuid AND logged_on = $2",
                               user_id, TEST_DAY)
            await conn.execute("DELETE FROM hearth.foods WHERE source = 'custom' AND source_id = $1",
                               CUSTOM_CODE)
    print("PASS")


async def main(user_id: str) -> None:
    await init_pool()
    try:
        await run(user_id)
    finally:
        await close_pool()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    try:
        asyncio.run(main(sys.argv[1]))
    except Fail:
        sys.exit(1)
