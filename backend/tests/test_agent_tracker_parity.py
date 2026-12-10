"""The agent (in-app chat and MCP) must be able to do everything the tracker UI
does (Andreas, 2026-12-03), and both adapters must expose the same tools (thesis:
only the transport may differ between them)."""

import asyncio
import re
from pathlib import Path

from fastapi.routing import APIRoute

from api import tracking
from api.agent_core import tracking_tools
from api.agent_core.context import ToolContext
from api.auth import CurrentUser

# Every tracker endpoint the app calls -> the agent tool that does the same.
# /parse is the app's own AI itemiser; an agent IS the itemiser, so it logs the
# result with propose_log_foods instead.
ROUTE_TO_TOOL = {
    ("GET", "/tracking/profile"): "get_goal",
    ("POST", "/tracking/profile/preview"): "preview_goal",
    ("PUT", "/tracking/profile"): "propose_update_goal",
    ("GET", "/tracking/weight"): "get_weights",
    ("PUT", "/tracking/weight"): "propose_log_weight",
    ("DELETE", "/tracking/weight/{logged_on}"): "propose_delete_weight",
    ("GET", "/tracking/day"): "get_food_day",
    ("GET", "/tracking/days"): "get_food_week",
    ("POST", "/tracking/parse"): "propose_log_foods",
    ("POST", "/tracking/entries"): "propose_log_foods",
    ("PATCH", "/tracking/entries/{entry_id}"): "propose_update_food_entry",
    ("DELETE", "/tracking/entries/{entry_id}"): "propose_delete_food_entry",
    ("GET", "/tracking/foods/search"): "search_foods",
    ("GET", "/tracking/foods/recent"): "get_recent_foods",
    ("GET", "/tracking/favorites"): "get_favorite_foods",
    ("PUT", "/tracking/favorites"): "propose_favorite_food",
    ("DELETE", "/tracking/favorites"): "propose_unfavorite_food",
    ("GET", "/tracking/barcode/{code}"): "lookup_barcode",
    ("POST", "/tracking/foods/custom"): "propose_create_product",
    ("GET", "/tracking/journey"): "get_journey",
    ("POST", "/tracking/checkin/accept"): "propose_accept_checkin",
    ("POST", "/tracking/checkin/dismiss"): "propose_dismiss_checkin",
    ("PUT", "/tracking/calibration"): "propose_set_calibration",
    ("GET", "/tracking/week"): "get_week_budget",
    ("GET", "/tracking/kcal-history"): "get_kcal_history",
    ("PUT", "/tracking/pace"): "propose_set_day_pace",
    ("PUT", "/tracking/meal-split"): "propose_set_meal_split",
    ("PUT", "/tracking/foods/edit"): "propose_edit_food",
}


def _mcp_tools() -> dict:
    from api.mcp_server import mcp_app

    return {t.name: t for t in asyncio.run(mcp_app.list_tools())}


def _chat_tools() -> dict:
    from api.agent_tools import build_chat_toolset

    user = CurrentUser(user_id="00000000-0000-0000-0000-000000000000", email=None,
                       raw_token="", claims={})
    ctx = ToolContext(user=user, household_id="00000000-0000-0000-0000-000000000000")
    return {t.name: t for t in build_chat_toolset(ctx, proposer=None)}


def test_every_tracker_endpoint_has_an_agent_tool():
    routes = {
        (method, route.path)
        for route in tracking.router.routes if isinstance(route, APIRoute)
        for method in route.methods
    }
    missing = routes - set(ROUTE_TO_TOOL)
    assert not missing, f"tracker endpoints without an agent tool: {sorted(missing)}"
    mcp = _mcp_tools()
    assert set(ROUTE_TO_TOOL.values()) <= set(mcp), set(ROUTE_TO_TOOL.values()) - set(mcp)


def test_both_adapters_expose_the_same_tools():
    mcp = set(_mcp_tools()) - {"apply_proposal", "apply_proposals"}
    assert mcp == set(_chat_tools())


def test_every_tracker_proposal_kind_has_an_executor():
    from api.pending_actions import _EXECUTORS

    src = Path(tracking_tools.__file__).read_text(encoding="utf-8")
    kinds = set(re.findall(r'kind="([a-z_.]+)"', src))
    assert kinds and kinds <= set(_EXECUTORS), kinds - set(_EXECUTORS)
    assert set(tracking_tools.TRACKER_EXECUTORS) <= set(_EXECUTORS)


def test_food_items_keep_their_schema_in_both_adapters():
    mcp = _mcp_tools()["propose_log_foods"].inputSchema
    item = mcp["properties"]["items"]["items"]
    ref = item.get("$ref", "").split("/")[-1]
    props = mcp["$defs"][ref]["properties"] if ref else item["properties"]
    assert {"food_key", "name", "amount", "unit", "kcal_per_100g"} <= set(props)
    chat = _chat_tools()["propose_log_foods"].function_schema.json_schema
    assert "items" in chat["properties"] and "slot" in chat["required"]


def test_estimated_item_becomes_an_estimated_food_with_its_unit():
    item = tracking_tools.FoodLogItem(
        name="Pågen-macka med smör och ost", amount=4, unit="st", grams_per_unit=70,
        kcal_per_100g=250, protein_per_100g=10, carbs_per_100g=30, fat_per_100g=10,
    )
    food, amount, unit = asyncio.run(tracking_tools._resolve_item(None, item))
    assert food.estimated and (amount, unit) == (4, "st")
    assert {s.unit: s.grams for s in food.servings}["st"] == 70
