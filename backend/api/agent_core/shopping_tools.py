"""Shopping-list tools for the shared agent core, so the user can talk through
the week's dinners and have the agent put the list together.

The list itself is derived: planned dinners (scaled by portions) plus the
household's always-buy template plus the week's free-text extras. Planning
dinners uses the calendar tools; these tools read the finished list and
propose extras. On approval the executors call the same shopping endpoint
functions the app calls.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import HTTPException

from api import meals, recipe_lines
from api import shopping as sh
from api.agent_core.context import Proposal, ToolContext
from api.auth import CurrentUser
from api.db import user_tx
from api.models import ShoppingExtraIn, ShoppingListOut
from api.store_sections import section_label


def _msg(ctx: ToolContext, en: str, sv: str) -> str:
    return sv if ctx.locale == "sv" else en


def _parse_day(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _is_uuid(value: str) -> bool:
    try:
        UUID(str(value))
        return True
    except ValueError:
        return False


async def get_shopping_list(ctx: ToolContext, start_date: str, end_date: str) -> str:
    """The shopping list for a date range (ISO YYYY-MM-DD, inclusive) exactly as
    the app shows it: ingredients of the dinners planned in the range (scaled by
    portions) plus the household's always-buy items, grouped by store section,
    then the free-text extras of every Mon–Sun week the range touches (with
    their item_id for removal). Ticked-off items are marked [x]. Use a Mon–Sun
    range for a weekly shop."""
    start, end = _parse_day(start_date), _parse_day(end_date)
    if start is None or end is None:
        return f"Invalid date — use ISO YYYY-MM-DD (got start={start_date!r}, end={end_date!r})."
    if end < start:
        return "end_date must be on or after start_date."

    out = await meals.shopping_list_for_range(
        start, end, True, user=ctx.user, household_id=ctx.household_id,
    )
    async with user_tx(ctx.user) as conn:
        ticked = await sh.checked_keys(conn, f"{start.isoformat()}_{end.isoformat()}")
    return format_shopping_list(out, ticked, start_date, end_date)


def format_shopping_list(
    out: ShoppingListOut, ticked: set[str], start_date: str, end_date: str,
) -> str:
    lines = [f"Shopping list {start_date} → {end_date}:"]
    for cat in out.categories:
        lines.append(f"\n{section_label(cat.category)}:")
        for it in cat.items:
            mark = "[x]" if it.key in ticked else "[ ]"
            qty = recipe_lines.shown_amount(it)
            extra = " (always-buy)" if it.source == "template" else ""
            if it.food_id is not None and it.note:
                extra += f" ({it.note})"
            lines.append(f"  {mark} {it.name} — {qty}{extra}")
    if out.extras:
        lines.append("\nExtras:")
        for ex in out.extras:
            mark = "[x]" if ex.checked else "[ ]"
            qty = f" — {ex.quantity}" if ex.quantity else ""
            lines.append(
                f"  {mark} {ex.name}{qty} (week of {ex.week_start.isoformat()}, item_id={ex.id})"
            )
    if len(lines) == 1:
        return (
            f"Nothing on the list for {start_date} → {end_date}: no dinners planned "
            "and no extras. Plan dinners with propose_add_meal_to_calendar or add "
            "items with propose_add_shopping_items."
        )
    if out.missing_recipes:
        lines.append(f"\n(Skipped {len(out.missing_recipes)} meal(s) whose recipe no longer exists.)")
    return "\n".join(lines)


async def propose_add_shopping_items(
    ctx: ToolContext, items: list[ShoppingExtraIn], week_of: str,
) -> Proposal | str:
    """PROPOSE adding free-text items to a week's shopping list — things not
    covered by a planned dinner ("Mjölk" / "2 l", "Toalettpapper", "Kaffe").
    `week_of` is any ISO date in the Mon–Sun week the shop is for. `quantity`
    is optional free text. Dinner ingredients come from the planned meals, so
    don't add those here; check get_shopping_list first to avoid duplicates."""
    day = _parse_day(week_of)
    if day is None:
        return f"Invalid week_of {week_of!r} — use ISO YYYY-MM-DD."
    if not items:
        return "No items given."
    week_start = sh.monday_of(day)
    names = ", ".join(
        f"{it.name} ({it.quantity})" if it.quantity else it.name for it in items
    )
    return Proposal(
        kind="shopping.add_extras",
        summary=_msg(ctx,
            f"Add to the shopping list for the week of {week_start.isoformat()}: {names}.",
            f"Lägg till på inköpslistan för veckan {week_start.isoformat()}: {names}."),
        params={
            "week_of": week_start.isoformat(),
            "items": [it.model_dump() for it in items],
        },
    )


async def propose_remove_shopping_item(ctx: ToolContext, item_id: str) -> Proposal | str:
    """PROPOSE removing one free-text extra from the shopping list. `item_id`
    comes from get_shopping_list. (Dinner ingredients leave the list when the
    dinner is removed from the calendar or its portions change.)"""
    if not _is_uuid(item_id):
        return f"Invalid item id '{item_id}'."
    async with user_tx(ctx.user) as conn:
        row = await conn.fetchrow(
            "SELECT name, week_start FROM hearth.shopping_extras WHERE id = $1::uuid", item_id,
        )
    if row is None:
        return f"Shopping item {item_id} not found."
    return Proposal(
        kind="shopping.remove_extra",
        summary=_msg(ctx,
            f'Remove "{row["name"]}" from the shopping list (week of {row["week_start"].isoformat()}).',
            f'Ta bort "{row["name"]}" från inköpslistan (veckan {row["week_start"].isoformat()}).'),
        params={"item_id": item_id},
    )


ExecResult = tuple[str, dict[str, str]]


async def _household_for(user: CurrentUser) -> str | None:
    async with user_tx(user) as conn:
        return await conn.fetchval(
            "SELECT household_id::text FROM public.household_members "
            "WHERE user_id = $1::uuid LIMIT 1",
            user.user_id,
        )


async def _exec_add_extras(user: CurrentUser, p: dict) -> ExecResult:
    household_id = await _household_for(user)
    if household_id is None:
        return "Could not determine household.", {}
    items = [ShoppingExtraIn(**it) for it in p["items"]]
    added = await sh.add_extras(
        items, week_of=date.fromisoformat(p["week_of"]), user=user, household_id=household_id,
    )
    return (
        f"Added {len(added)} item(s) to the shopping list for the week of {p['week_of']}.",
        {"item_ids": ",".join(a.id for a in added)},
    )


async def _exec_remove_extra(user: CurrentUser, p: dict) -> ExecResult:
    try:
        await sh.delete_extra(UUID(p["item_id"]), user=user)
    except HTTPException:
        return "That shopping item was already removed.", {}
    return "Removed it from the shopping list.", {}


SHOPPING_EXECUTORS = {
    "shopping.add_extras": _exec_add_extras,
    "shopping.remove_extra": _exec_remove_extra,
}

READ_TOOLS = [get_shopping_list]

WRITE_TOOLS = [propose_add_shopping_items, propose_remove_shopping_item]
