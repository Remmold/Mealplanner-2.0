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
from api.db import close_pool, init_pool
from api.main import app

DAY = "2000-01-01"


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

            if with_ai:
                r = await c.post("/tracking/parse", data={"text": "två kokta ägg och en skiva knäckebröd med smör",
                                                          "slot": "breakfast", "locale": "sv"})
                check(r.status_code == 200, f"AI parse -> {r.status_code}")
                items = r.json()["items"]
                print("        " + "; ".join(f"{i['amount']} {i['unit']} {i['food']['name']}" for i in items))
                check(any(i["unit"] != "g" for i in items), "AI uses household units")
        finally:
            for eid in created:
                await c.delete(f"/tracking/entries/{eid}")
            if fav_key:
                await c.delete("/tracking/favorites", params={"key": fav_key})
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
