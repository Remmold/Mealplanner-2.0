"""Week shopping extras through the agent (Andreas, 2026-12-11: plan the week in
chat and have the agent make the list) and joining a household from an
existing one (recipes come along when the old household empties)."""

import asyncio
import re
from datetime import date
from pathlib import Path

from api.agent_core import shopping_tools
from api.agent_core.context import ToolContext
from api.auth import CurrentUser
from api.households import _leave_for_switch, _switch_blocked_reason
from api.models import ShoppingExtraIn
from api.shopping import monday_of

_USER = CurrentUser(user_id="00000000-0000-0000-0000-000000000000", email=None,
                    raw_token="", claims={})
_CTX = ToolContext(user=_USER, household_id="00000000-0000-0000-0000-000000000000")


def test_shopping_tools_are_in_both_adapters_with_executors():
    from api.mcp_server import mcp_app
    from api.pending_actions import _EXECUTORS

    mcp = {t.name for t in asyncio.run(mcp_app.list_tools())}
    names = {f.__name__ for f in shopping_tools.READ_TOOLS + shopping_tools.WRITE_TOOLS}
    assert names <= mcp, names - mcp

    src = Path(shopping_tools.__file__).read_text(encoding="utf-8")
    kinds = set(re.findall(r'kind="([a-z_.]+)"', src))
    assert kinds and kinds <= set(_EXECUTORS), kinds - set(_EXECUTORS)


def test_extras_belong_to_the_monday_of_their_week():
    assert monday_of(date(2026, 12, 14)) == date(2026, 12, 14)  # Monday
    assert monday_of(date(2026, 12, 20)) == date(2026, 12, 14)  # Sunday
    assert monday_of(date(2026, 12, 11)) == date(2026, 12, 7)   # Friday


def test_add_items_proposal_is_keyed_by_week_start():
    p = asyncio.run(shopping_tools.propose_add_shopping_items(
        _CTX, [ShoppingExtraIn(name="Mjölk", quantity="2 l"), ShoppingExtraIn(name="Kaffe")],
        "2026-12-17",
    ))
    assert p.kind == "shopping.add_extras"
    assert p.params["week_of"] == "2026-12-14"
    assert [i["name"] for i in p.params["items"]] == ["Mjölk", "Kaffe"]
    assert "Mjölk (2 l)" in p.summary


class _FakeConn:
    def __init__(self):
        self.sql: list[str] = []

    async def execute(self, sql, *args):
        self.sql.append(" ".join(sql.split()))


def _membership(role: str, members: int) -> dict:
    return {"household_id": "old", "role": role, "name": "Hers", "member_count": members}


def test_last_member_switching_brings_recipes_before_the_household_is_deleted():
    conn = _FakeConn()
    asyncio.run(_leave_for_switch(conn, _membership("owner", 1), "new", _USER.user_id))
    assert conn.sql[0].startswith("UPDATE hearth.recipes SET household_id")
    assert conn.sql[1].startswith("DELETE FROM public.household_members")
    assert conn.sql[2].startswith("DELETE FROM public.households")


def test_leaving_a_shared_household_leaves_its_recipes():
    conn = _FakeConn()
    asyncio.run(_leave_for_switch(conn, _membership("member", 2), "new", _USER.user_id))
    assert len(conn.sql) == 1 and conn.sql[0].startswith("DELETE FROM public.household_members")


def test_owner_with_other_members_cannot_switch():
    assert _switch_blocked_reason(_membership("owner", 2))
    assert _switch_blocked_reason(_membership("owner", 1)) is None
    assert _switch_blocked_reason(_membership("member", 3)) is None


# --- Ticks keyed by the shopping list line (ticket 02) ---

def _legacy_list():
    from api.shopping import legacy_items
    return legacy_items(
        totals_g={101: 450.0, 202: 1000.0},
        sources={101: {"recipe"}, 202: {"template"}},
        notes={202: "laktosfri"},
        meta={101: {"name": "Nötfärs", "category": "Kött"},
              202: {"name": "Mjölk", "category": "Mejeri"}},
        units={202: {"display_unit": "l", "grams_per_unit": 1000.0, "round_step": 1.0}},
    )


def test_every_legacy_and_always_buy_line_is_keyed_by_its_usda_food():
    items = {it.name: it for it in _legacy_list()}
    assert items["Nötfärs"].key == "fdc:101"
    assert items["Mjölk"].key == "fdc:202"
    assert all(it.food_id is None for it in items.values())


def test_legacy_lines_keep_their_current_fields():
    items = {it.name: it for it in _legacy_list()}
    mince, milk = items["Nötfärs"], items["Mjölk"]
    assert (mince.fdc_id, mince.category, mince.quantity_g) == (101, "Kött", 450.0)
    assert (mince.display_quantity, mince.display_unit, mince.source) == (450, "g", "recipe")
    assert (milk.display_quantity, milk.display_unit) == (1, "l")
    assert (milk.source, milk.note) == ("template", "laktosfri")


def test_a_tick_names_a_line_key():
    import pytest
    from pydantic import ValidationError
    from api.shopping import ShoppingCheckIn

    assert ShoppingCheckIn(range_key="2026-12-14_2026-12-20", key="fdc:101", checked=True).key == "fdc:101"
    assert ShoppingCheckIn(range_key="2026-12-14_2026-12-20", key="food:7", checked=False).key == "food:7"
    for bad in ("101", "fdc:", "fdc:abc", "extra:1", "food:1 "):
        with pytest.raises(ValidationError):
            ShoppingCheckIn(range_key="2026-12-14_2026-12-20", key=bad, checked=True)


def test_a_tick_key_with_an_id_too_large_for_the_database_is_rejected():
    import pytest
    from pydantic import ValidationError
    from api.shopping import ShoppingCheckIn

    ok = ShoppingCheckIn(range_key="2026-12-14_2026-12-20", key="fdc:2147483647", checked=True)
    assert ok.key == "fdc:2147483647"
    for bad in ("fdc:99999999999999999999", "fdc:2147483648", "food:12345678901"):
        with pytest.raises(ValidationError):
            ShoppingCheckIn(range_key="2026-12-14_2026-12-20", key=bad, checked=True)


def test_agent_list_marks_ticked_lines_by_key():
    from api.models import ShoppingListCategory, ShoppingListOut

    items = _legacy_list()
    out = ShoppingListOut(
        categories=[ShoppingListCategory(category=it.category, sort_index=0, items=[it]) for it in items],
        missing_recipes=[],
    )
    text = shopping_tools.format_shopping_list(out, {"fdc:202"}, "2026-12-14", "2026-12-20")
    assert "[x] Mjölk — 1 l (always-buy)" in text
    assert "[ ] Nötfärs — 450 g" in text
