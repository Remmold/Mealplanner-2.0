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
