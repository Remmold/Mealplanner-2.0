"""End-to-end check of the food logger's API against the configured database.

    uv run python -m scripts.smoke_tracker <user_id> [--ai]

Runs the real FastAPI app in-process as <user_id> (auth dependency overridden,
so no token is minted), on a far-past date so nothing shows up in real days,
and deletes everything it creates. --ai also runs one AI parse (costs a credit).
Exits 1 on the first failed step.
"""

from __future__ import annotations

import asyncio
import sys

import httpx

from api.auth import CurrentUser, get_current_user
from api.db import close_pool, init_pool, service_tx
from api.main import app

DAY = "2000-01-01"
# Made-up barcode for the hand-entered product check (not a real product).
CUSTOM_CODE = "0000000000031"


class Fail(Exception):
    pass


def check(cond: bool, what: str) -> None:
    print(("  ok    " if cond else "  FAIL  ") + what)
    if not cond:
        raise Fail(what)


async def run(user_id: str, with_ai: bool) -> None:
    user = CurrentUser(user_id=user_id, email=None, raw_token="",
                       claims={"sub": user_id, "role": "authenticated"})
    app.dependency_overrides[get_current_user] = lambda: user
    await init_pool()
    created: list[str] = []
    fav_key: str | None = None
    weighed_in = False
    pace_touched, pace_before = False, None
    custom_ids: list[str] = []
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://smoke", timeout=120) as c:
        try:
            r = await c.get("/tracking/foods/search", params={"q": "knäckebröd", "locale": "sv"})
            hits = r.json()
            check(r.status_code == 200 and len(hits) > 0, f"search 'knäckebröd' -> {len(hits)} hits")
            top = hits[0]
            check(top["unit"] != "g", f"top hit '{top['food']['name']}' suggests {top['amount']} {top['unit']}")

            r = await c.get("/tracking/foods/search", params={"q": "ägg kokt"})
            check(r.status_code == 200 and len(r.json()) > 0, "multi-word search 'ägg kokt' finds foods")

            units = {s["unit"]: s["grams"] for s in top["food"]["servings"]}
            check("st" in units and units["st"] == units.get("skiva", units["st"]),
                  f"knäckebröd can be counted in st ({units.get('st')} g, same as a skiva)")

            body = {"eaten_on": DAY, "slot": "breakfast", "source": "search",
                    "foods": [{"food": top["food"], "amount": 2, "unit": top["unit"]}]}
            r = await c.post("/tracking/entries", json=body)
            check(r.status_code == 201, f"log 2 {top['unit']} -> {r.status_code}")
            entry = r.json()[0]
            created.append(entry["id"])
            serving = next(s for s in top["food"]["servings"] if s["unit"] == top["unit"])
            want_kcal = round(top["food"]["per100"]["kcal"] * 2 * serving["grams"] / 100, 1)
            check(abs(entry["totals"]["kcal"] - want_kcal) < 0.2,
                  f"server kcal {entry['totals']['kcal']} == amount × unit grams × per100 ({want_kcal})")

            r = await c.patch(f"/tracking/entries/{entry['id']}", json={"amount": 50, "unit": "g", "slot": "lunch"})
            e2 = r.json()
            check(r.status_code == 200 and e2["grams"] == 50 and e2["slot"] == "lunch",
                  "edit to 50 g in lunch recomputes grams and moves meal")

            r = await c.get("/tracking/day", params={"date": DAY})
            day = r.json()
            check(any(e["id"] == entry["id"] for e in day["entries"]), "day view lists the entry")
            check(day["meal_targets"] is None or sum(day["meal_targets"].values()) == day["targets"]["kcal"],
                  "meal budgets add up to the daily target")

            r = await c.get("/tracking/days", params={"start": DAY, "end": DAY})
            check(r.status_code == 200 and DAY in r.json(), "week strip sees the logged day")

            r = await c.get("/tracking/foods/recent")
            check(any(h["food"]["key"] == top["food"]["key"] for h in r.json()), "recent foods include it")

            r = await c.put("/tracking/favorites", json={"food": top["food"], "amount": 1, "unit": top["unit"]})
            fav_key = top["food"]["key"]
            r = await c.get("/tracking/favorites")
            check(any(h["food"]["key"] == fav_key for h in r.json()), "favourite saved and listed")

            r = await c.post("/tracking/entries", json={"eaten_on": DAY, "slot": "snack", "source": "manual",
                                                        "title": "Smoke", "manual": {"kcal": 123}})
            check(r.status_code == 201 and r.json()[0]["totals"]["kcal"] == 123, "quick add 123 kcal")
            created.append(r.json()[0]["id"])

            r = await c.get("/tracking/barcode/5449000000996")
            check(r.status_code == 200, f"barcode 5449000000996 (Coca-Cola) -> {r.status_code}")
            check(r.json()["food"]["per100"]["kcal"] > 30, f"barcode kcal/100 g = {r.json()['food']['per100']['kcal']}")
            r = await c.get("/tracking/barcode/0000000000000")
            check(r.status_code == 404, "unknown barcode -> 404")

            r = await c.post("/tracking/foods/custom", json={
                "barcode": CUSTOM_CODE, "name": "Smoke pizza", "brand": "Smoke",
                "kcal": 232, "protein_g": 9.5, "carbs_g": 26, "fat_g": 10, "package_g": 560,
            })
            custom_ids.append(CUSTOM_CODE)
            check(r.status_code == 201 and r.json()["food"]["key"] == f"custom:{CUSTOM_CODE}",
                  "hand-entered product saved under its barcode")
            r = await c.get(f"/tracking/barcode/{CUSTOM_CODE}")
            hit = r.json()
            check(r.status_code == 200 and hit["food"]["name"] == "Smoke pizza",
                  "scanning that barcode now finds the hand-entered product")
            r = await c.post("/tracking/entries", json={
                "eaten_on": DAY, "slot": "dinner", "source": "barcode",
                "foods": [{"food": hit["food"], "amount": 1, "unit": "forp"}]})
            created.append(r.json()[0]["id"])
            check(r.status_code == 201 and abs(r.json()[0]["totals"]["kcal"] - 1299.2) < 0.2,
                  f"1 förpackning of it = {r.json()[0]['totals']['kcal']} kcal (560 g × 232)")
            r = await c.get("/tracking/foods/search", params={"q": "smoke pizza"})
            check(any(h["food"]["key"] == f"custom:{CUSTOM_CODE}" for h in r.json()),
                  "the hand-entered product shows up in search")
            r = await c.post("/tracking/foods/custom", json={"name": "Smoke bar", "kcal": 480, "package_g": 45})
            custom_ids.append(r.json()["food"]["key"].split(":", 1)[1])
            check(r.status_code == 201 and r.json()["unit"] == "forp",
                  "a product without barcode is saved too; a 45 g bar suggests the whole pack")

            saved = (await c.get("/tracking/profile")).json()
            if saved["targets"]:
                fields = ("sex", "birth_year", "height_cm", "activity", "goal_weight_kg",
                          "weekly_loss_kg", "kcal_target_override")
                base = {k: saved[k] for k in fields}
                w = saved["current_weight_kg"]
                p1 = (await c.post("/tracking/profile/preview", json={**base, "current_weight_kg": w})).json()
                check(p1["targets"]["kcal"] == saved["targets"]["kcal"],
                      f"preview with saved values = saved target ({p1['targets']['kcal']} kcal)")
                p2 = (await c.post("/tracking/profile/preview", json={**base, "current_weight_kg": w - 10})).json()
                p3 = (await c.post("/tracking/profile/preview",
                                   json={**base, "current_weight_kg": w, "activity": "very_active"})).json()
                check(p2["targets"]["kcal"] != p1["targets"]["kcal"] and p3["targets"]["kcal"] != p1["targets"]["kcal"],
                      f"preview follows weight ({p2['targets']['kcal']}) and activity ({p3['targets']['kcal']})")
                check((await c.get("/tracking/profile")).json() == saved, "preview saves nothing")

                await c.put("/tracking/weight", json={"logged_on": DAY, "weight_kg": 120})
                weighed_in = True
                k1 = (await c.get("/tracking/day", params={"date": DAY})).json()["targets"]["kcal"]
                await c.put("/tracking/weight", json={"logged_on": DAY, "weight_kg": 110})
                k2 = (await c.get("/tracking/day", params={"date": DAY})).json()["targets"]["kcal"]
                check(k1 != k2, f"a new weigh-in changes that day's target ({k1} -> {k2} kcal)")

                # Weekly budget: what DAY (a Saturday) over- or under-ate moves Sunday's target.
                nxt = "2000-01-02"
                wk = (await c.get("/tracking/week", params={"date": nxt})).json()
                ate = sum(e["totals"]["kcal"] for e in (await c.get("/tracking/day", params={"date": DAY})).json()["entries"])
                sat = next(x for x in wk["days"] if x["day"] == DAY)
                check(wk["balance_before"] == round(sat["target"] - ate),
                      f"Sunday carries Saturday's balance ({wk['balance_before']} kcal)")
                want = wk["base"] + wk["balance_before"]
                floor = 1500 if saved["sex"] == "male" else 1200
                check(wk["adjusted"] == round(max(min(floor, wk["base"]), min(wk["base"] * 1.25, want))),
                      f"Sunday's target {wk['base']} → {wk['adjusted']} (floor/cap respected)")
                sun = (await c.get("/tracking/day", params={"date": nxt})).json()
                check(sun["targets"]["kcal"] == wk["adjusted"] and sun["base_target_kcal"] == wk["base"],
                      "the day view's ring target is the adjusted one, with the normal one alongside")
                r = await c.get("/tracking/kcal-history", params={"weeks": 4})
                check(r.status_code == 200 and len(r.json()["weeks"]) == 4, "kcal history for 4 weeks")

                # Day pace: the settings round-trip; a window ending before it starts is refused.
                pace_before = saved["day_pace"]
                trial = {"enabled": True, "day_start": "06:30", "day_end": "22:00", "breakfast_start": "06:30",
                 "breakfast_end": "08:00", "lunch_start": "12:00", "lunch_end": "13:00",
                 "dinner_start": "18:00", "dinner_end": "19:30"}
                r = await c.put("/tracking/pace", json=trial)
                pace_touched = True
                check(r.status_code == 200 and r.json()["day_pace"] == trial, "day pace saves and comes back")
                r = await c.put("/tracking/pace", json={**trial, "lunch_start": "14:00"})
                check(r.status_code == 422, "a meal window ending before it starts is refused")
            else:
                print("  skip  target checks: no complete goal profile for this user")

            if with_ai:
                r = await c.post("/tracking/parse", data={"text": "två kokta ägg och en skiva knäckebröd med smör",
                                                          "slot": "breakfast", "locale": "sv"})
                check(r.status_code == 200, f"AI parse -> {r.status_code}")
                items = r.json()["items"]
                print("        " + "; ".join(f"{i['amount']} {i['unit']} {i['food']['name']}" for i in items))
                check(any(i["unit"] != "g" for i in items), "AI uses household units")
        finally:
            if weighed_in:
                await c.delete(f"/tracking/weight/{DAY}")
            if pace_touched:
                async with service_tx() as conn:
                    await conn.execute("UPDATE hearth.body_profiles SET day_pace = $2 WHERE user_id = $1::uuid",
                                       user_id, pace_before)
            for eid in created:
                await c.delete(f"/tracking/entries/{eid}")
            if fav_key:
                await c.delete("/tracking/favorites", params={"key": fav_key})
            if custom_ids:
                async with service_tx() as conn:
                    await conn.execute(
                        "DELETE FROM hearth.foods WHERE source = 'custom' AND source_id = ANY($1::text[])",
                        custom_ids,
                    )
            await close_pool()
    print("PASS")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    try:
        asyncio.run(run(sys.argv[1], "--ai" in sys.argv))
    except Fail:
        sys.exit(1)
