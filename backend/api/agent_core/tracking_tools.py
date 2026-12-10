"""Calorie-tracker tools for the shared agent core: everything the tracker UI
can do, as reads plus propose_* writes, so the in-app chat and the MCP server
(Claude Code etc.) can log food, weights and goals on the user's behalf.

Writes only PROPOSE (return a Proposal); on approval the executors at the bottom
call the very same tracker endpoint functions the app's UI calls, so the two
paths can't drift apart. The food log is per user (RLS user_id = auth.uid()),
so everything runs as `ctx.user`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

from api import tracking as tr
from api.agent_core.context import Proposal, ToolContext
from api.auth import CurrentUser
from api.day_pace import DayPace, day_fraction, expected_kcal, snack_allowed_now, snack_budget
from api.db import user_tx
from api.food_catalog import CustomFoodIn, FoodHit, resolve_food_key, valid_barcode
from api.food_parse import ParsedItem, ground_items
from api.servings import UNITS, Food, edited_food, grams_for, totals_for

SLOTS = ("breakfast", "lunch", "dinner", "snack")
_SLOT_NAMES = {
    "breakfast": ("Breakfast", "Frukost"),
    "lunch": ("Lunch", "Lunch"),
    "dinner": ("Dinner", "Middag"),
    "snack": ("Snacks", "Mellanmål"),
}


class FoodLogItem(BaseModel):
    """One food to log. Either `food_key` (from search_foods, get_recent_foods,
    get_favorite_foods or lookup_barcode) plus amount + one of that food's units,
    or — for something not in the database — `name` plus your own estimate:
    unit, grams_per_unit and the per-100 g values. `name` is the food only, never
    an amount ("Pågen limpa", not "Pågen limpa (5 skivor)"): count slices and
    pieces as amount 5, unit "skiva" with grams_per_unit 35, so it can be reused."""

    food_key: str | None = None
    name: str | None = None
    amount: float = Field(gt=0, le=10000)
    unit: str = "g"
    grams_per_unit: float | None = Field(None, gt=0)
    kcal_per_100g: float | None = Field(None, ge=0, le=950)
    protein_per_100g: float | None = Field(None, ge=0, le=100)
    carbs_per_100g: float | None = Field(None, ge=0, le=100)
    fat_per_100g: float | None = Field(None, ge=0, le=100)


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def _sv(ctx: ToolContext) -> bool:
    return (getattr(ctx, "locale", "en") or "en").lower().startswith("sv")


def _msg(ctx: ToolContext, en: str, sv: str) -> str:
    return sv if _sv(ctx) else en


def _slot(ctx: ToolContext, slot: str) -> str:
    en, sv = _SLOT_NAMES[slot]
    return sv if _sv(ctx) else en


def _n(x: float) -> str:
    return f"{x:g}" if abs(x) < 1000 else f"{round(x):,}".replace(",", " ")


def _unit_label(food: Food, unit: str, sv: bool) -> str:
    for s in food.servings:
        if s.unit == unit:
            return s.label_sv if sv else s.label_en
    return unit


def _portion(food: Food, amount: float, unit: str, sv: bool) -> str:
    grams = grams_for(food, amount, unit)
    label = _unit_label(food, unit, sv)
    return f"{_n(amount)} {label}" + ("" if unit == "g" else f" ({_n(grams)} g)")


def _food_line(food: Food, sv: bool) -> str:
    p = food.per100
    units = ", ".join(f"{s.unit} {_n(s.grams)} g" for s in food.servings if s.unit != "g")
    brand = f" ({food.brand})" if food.brand else ""
    est = " [estimate]" if food.estimated else ""
    return (
        f"food_key={food.key} | {food.name}{brand}{est} | {_n(p.kcal)} kcal, "
        f"P {_n(p.protein_g)} / C {_n(p.carbs_g)} / F {_n(p.fat_g)} g per 100 g | "
        f"units: {units + ', g' if units else 'g'}"
    )


def _hit_line(h: FoodHit, sv: bool) -> str:
    kcal = totals_for(h.food, grams_for(h.food, h.amount, h.unit)).kcal
    flags = "".join([" | recently logged" if h.recent else "", " | favourite" if h.favorite else ""])
    return (
        f"{_food_line(h.food, sv)} | suggested: {_portion(h.food, h.amount, h.unit, sv)} "
        f"= {round(kcal)} kcal{flags}"
    )


def _entry_line(e: tr.EntryOut, sv: bool) -> str:
    if e.food and e.amount is not None and e.unit:
        what = f"{e.food.name} | {_portion(e.food, e.amount, e.unit, sv)}"
    else:
        what = f"{e.title} | quick add"
    return f"entry_id={e.id} | {what} | {round(e.totals.kcal)} kcal"


def _parse_day(value: str) -> date:
    return date.fromisoformat(value) if value else date.today()


def _error(e: Exception) -> str:
    if isinstance(e, HTTPException):
        return str(e.detail)
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
    return str(e)


# ---------------------------------------------------------------------------
# READ tools
# ---------------------------------------------------------------------------


async def get_food_day(ctx: ToolContext, day: str = "") -> str:
    """Read one day's food log (default today; `day` = YYYY-MM-DD): daily kcal target,
    eaten and left, protein/carbs/fat against their targets, each meal's kcal budget,
    and every logged food with its entry_id (needed to change or remove it)."""
    try:
        out: tr.DayOut = await tr.get_day(_parse_day(day), ctx.user)
    except Exception as e:  # noqa: BLE001 — surfaced to the agent
        return f"Error: {_error(e)}"
    sv = _sv(ctx)
    t, tot = out.targets, out.totals
    lines = [f"Day {out.date}"]
    if t:
        adjusted = (f" (normally {out.base_target_kcal}, adjusted by the weekly budget — see "
                    "get_week_budget)") if out.base_target_kcal not in (None, t.kcal) else ""
        lines.append(
            f"Target {t.kcal} kcal{adjusted} · eaten {round(tot.kcal)} · left {t.kcal - round(tot.kcal)} · "
            f"protein {round(tot.protein_g)}/{t.protein_g} g · carbs {round(tot.carbs_g)}/{t.carbs_g} g · "
            f"fat {round(tot.fat_g)}/{t.fat_g} g"
        )
    else:
        lines.append(f"Eaten {round(tot.kcal)} kcal (no goal set — see get_goal).")
    budgets = dict(out.meal_targets or {})
    if t and out.meal_targets and out.date == date.today().isoformat():
        prof = await tr.get_body_profile(ctx.user)
        if prof.day_pace and prof.day_pace.enabled:
            now = datetime.now().time()
            expected = expected_kcal(now, prof.day_pace, out.meal_targets)
            diff = round(tot.kcal) - expected
            where = "on pace" if abs(diff) < 50 else f"{abs(diff)} kcal {'ahead of' if diff > 0 else 'behind'} pace"
            lines.append(f"Day pace ({now:%H:%M}, {round(day_fraction(now, prof.day_pace) * 100)} % of the day "
                         f"gone): about {expected} kcal would be eaten by now on these meal times — {where}")
            eaten = {sl: sum(e.totals.kcal for e in out.entries if e.slot == sl) for sl in SLOTS}
            snacks = budgets["snack"] = snack_budget(now, prof.day_pace, out.meal_targets, eaten)
            lines.append(f"Snack buffer: {snacks} kcal for snacks today (normally {out.meal_targets.get('snack', 0)}; "
                         f"meals' excess comes off it, finished meals' leftovers go onto it) — "
                         f"{round(eaten['snack'])} eaten, {snack_allowed_now(now, prof.day_pace, snacks)} allowed by now")
    for slot in SLOTS:
        entries = [e for e in out.entries if e.slot == slot]
        kcal = round(sum(e.totals.kcal for e in entries))
        budget = f" / {budgets[slot]}" if out.meal_targets else ""
        lines.append(f"{_slot(ctx, slot)} ({slot}): {kcal}{budget} kcal")
        lines += [f"  - {_entry_line(e, sv)}" for e in entries]
    return "\n".join(lines)


async def get_food_week(ctx: ToolContext, start_date: str = "", end_date: str = "") -> str:
    """kcal eaten per day over a date range (default the last 7 days ending today),
    with the daily target, like the app's week strip. Days without food are listed
    as 0."""
    try:
        end = _parse_day(end_date)
        start = date.fromisoformat(start_date) if start_date else end - timedelta(days=6)
        per_day = await tr.get_days(start, end, ctx.user)
        prof = await tr.get_body_profile(ctx.user)
    except Exception as e:  # noqa: BLE001
        return f"Error: {_error(e)}"
    target = f" (target {prof.targets.kcal} kcal/day)" if prof.targets else ""
    lines = [f"kcal per day {start.isoformat()} – {end.isoformat()}{target}:"]
    d = start
    while d <= end:
        lines.append(f"  {d.isoformat()} {d.strftime('%a')}: {round(per_day.get(d.isoformat(), 0))} kcal")
        d += timedelta(days=1)
    return "\n".join(lines)


async def search_foods(ctx: ToolContext, query: str) -> str:
    """Search foods the way the app's search box does: the user's own logged foods
    first, then the Swedish food database (Livsmedelsverket, everyday Swedish names
    work best: 'ägg', 'knäckebröd', 'mellanmjölk'), plus scanned and hand-entered
    products. Each hit has a food_key, nutrition per 100 g, its household units with
    grams (st, skiva, dl, msk, portion, förpackning …) and a suggested portion. Log
    with propose_log_foods using the food_key, an amount and one of the listed units."""
    try:
        hits = await tr.search_foods(query, "sv", ctx.user)
    except Exception as e:  # noqa: BLE001
        return f"Error: {_error(e)}"
    if not hits:
        return (f"No foods found for '{query}'. Try a shorter everyday word, look up a "
                "barcode, or log it as an estimated food (name + per-100 g values).")
    return "\n".join(_hit_line(h, _sv(ctx)) for h in hits[:15])


async def get_recent_foods(ctx: ToolContext) -> str:
    """The user's recently logged foods, newest first, each with the portion they
    used last time (the app's 'Senaste' tab). Good for re-logging usual meals."""
    hits = await tr.recent_foods(ctx.user)
    if not hits:
        return "Nothing logged yet."
    return "\n".join(_hit_line(h, _sv(ctx)) for h in hits)


async def get_favorite_foods(ctx: ToolContext) -> str:
    """The user's favourite foods with their saved portion (the app's 'Favoriter' tab)."""
    hits = await tr.list_favorites(ctx.user)
    if not hits:
        return "No favourites yet."
    return "\n".join(_hit_line(h, _sv(ctx)) for h in hits)


async def lookup_barcode(ctx: ToolContext, barcode: str) -> str:
    """Look up a product by its EAN/UPC barcode digits, like scanning it in the app:
    the user's hand-entered products first, then Open Food Facts. Returns the
    product as a food_key line, or says it isn't found (then offer
    propose_create_product with the label values, or log an estimate)."""
    try:
        hit = await tr.barcode_lookup(barcode.strip(), ctx.user)
    except HTTPException as e:
        if e.status_code == 404:
            return (f"Product {barcode} isn't in Open Food Facts. Ask for the label values "
                    "(kcal/protein/carbs/fat per 100 g, package size) and use "
                    "propose_create_product, or log it as an estimated food.")
        return f"Error: {_error(e)}"
    return _hit_line(hit, _sv(ctx))


async def get_goal(ctx: ToolContext) -> str:
    """The user's goal and the daily targets it gives: sex, birth year, height,
    latest weight, activity, goal weight, weekly pace, any fixed kcal target, then
    BMR, maintenance, daily kcal target, protein/carbs/fat, the four meal budgets
    and weeks to the goal. Targets are recalculated from the latest weigh-in."""
    p = await tr.get_body_profile(ctx.user)
    lines = [
        f"sex={p.sex} birth_year={p.birth_year} height_cm={p.height_cm} "
        f"latest_weight_kg={p.current_weight_kg} activity={p.activity} "
        f"goal_weight_kg={p.goal_weight_kg} weekly_loss_kg={p.weekly_loss_kg} "
        f"kcal_target_override={p.kcal_target_override} "
        f"burn_calibration_kcal={p.tdee_adjust_kcal:+d}"
    ]
    if p.targets:
        t = p.targets
        lines.append(
            f"BMR {t.bmr} · maintenance {t.tdee} · daily target {t.kcal} kcal"
            f"{' (raised to a safe minimum)' if t.floored else ''} · protein {t.protein_g} g · "
            f"carbs {t.carbs_g} g · fat {t.fat_g} g"
        )
        if p.meal_targets:
            lines.append("Meal budgets: " + ", ".join(
                f"{s} {p.meal_targets[s]} ({getattr(p.meal_split, s)} %)" for s in SLOTS))
        if p.weeks_to_goal is not None:
            lines.append(f"About {round(p.weeks_to_goal)} weeks to the goal weight at this pace.")
    else:
        lines.append("No targets yet: sex, birth year, height and a weigh-in are needed.")
    return "\n".join(lines)


async def _merged_profile(ctx: ToolContext, changes: dict) -> tuple[tr.BodyProfileIn, float | None]:
    cur = await tr.get_body_profile(ctx.user)
    base = tr.BodyProfileIn(**cur.model_dump(include=set(tr.BodyProfileIn.model_fields))).model_dump()
    weight = changes.pop("weight_kg", None)
    if changes.pop("clear_kcal_override", False):
        base["kcal_target_override"] = None
    base.update({k: v for k, v in changes.items() if v is not None})
    return tr.BodyProfileIn(**base), weight if weight is not None else cur.current_weight_kg


async def preview_goal(
    ctx: ToolContext,
    sex: str | None = None,
    birth_year: int | None = None,
    height_cm: float | None = None,
    weight_kg: float | None = None,
    activity: str | None = None,
    goal_weight_kg: float | None = None,
    weekly_loss_kg: float | None = None,
    kcal_target_override: int | None = None,
    clear_kcal_override: bool = False,
) -> str:
    """The app's goal calculator: what the daily targets WOULD be if these values
    changed (omitted values keep the user's current ones). Saves nothing. activity is
    sedentary|light|moderate|active|very_active; weekly_loss_kg 0–1."""
    try:
        prof, weight = await _merged_profile(ctx, dict(
            sex=sex, birth_year=birth_year, height_cm=height_cm, weight_kg=weight_kg,
            activity=activity, goal_weight_kg=goal_weight_kg, weekly_loss_kg=weekly_loss_kg,
            kcal_target_override=kcal_target_override, clear_kcal_override=clear_kcal_override,
        ))
        out = await tr.preview_body_profile(
            tr.ProfilePreviewIn(**prof.model_dump(), current_weight_kg=weight), ctx.user)
    except Exception as e:  # noqa: BLE001
        return f"Error: {_error(e)}"
    if not out.targets:
        return "Not enough values for a target: sex, birth year, height and weight are needed."
    t = out.targets
    weeks = f" · about {round(out.weeks_to_goal)} weeks to the goal" if out.weeks_to_goal else ""
    return (f"Would be: maintenance {t.tdee} · daily target {t.kcal} kcal · protein {t.protein_g} g · "
            f"carbs {t.carbs_g} g · fat {t.fat_g} g{weeks}. Nothing saved.")


async def get_weights(ctx: ToolContext, days: int = 90) -> str:
    """The user's weigh-ins over the last `days` days (default 90), oldest first."""
    rows = await tr.list_weight(max(1, min(days, 730)), ctx.user)
    if not rows:
        return "No weigh-ins in that period."
    return "\n".join(f"{w.logged_on}: {w.weight_kg:g} kg" for w in rows)


async def get_week_budget(ctx: ToolContext, day: str = "") -> str:
    """The weekly kcal budget (Monday–Sunday) around `day` (default today): the week
    is one budget, so kcal over or under target on earlier days is spread over the
    days left. Shows each day's normal and adjusted target and what was eaten, the
    balance carried into the day, and the day's catch-up target (never below the safe
    floor, never above the normal target). Unlogged past days count as eaten at target."""
    try:
        w = await tr.get_week(_parse_day(day), ctx.user)
    except Exception as e:  # noqa: BLE001
        return f"Error: {_error(e)}"
    lines = [f"Week {w.week_start}–{w.week_end} · budget {w.budget} kcal · eaten so far {w.eaten_so_far}"]
    for x in w.days:
        eaten = "not logged" if x.eaten is None else f"ate {round(x.eaten)}"
        adj = f" (adjusted {x.adjusted})" if x.adjusted not in (None, x.target) else ""
        lines.append(f"  {x.day}: target {x.target if x.target is not None else '—'}{adj} · {eaten}")
    if w.adjusted is not None:
        carried = ("on budget" if w.balance_before == 0 else
                   f"{abs(w.balance_before)} kcal {'under' if w.balance_before > 0 else 'over'}")
        lines.append(f"Carried into {day or 'today'}: {carried} → target {w.adjusted} kcal "
                     f"(normal {w.base}) for each of the {w.remaining_days} days left")
        if w.floor_limited:
            lines.append(f"Held at the safe minimum; {abs(w.unabsorbed)} kcal can't be caught up this week.")
        if w.cap_limited:
            lines.append(f"Saved kcal aren't added to later days; {w.unabsorbed} saved kcal won't be used this week.")
    return "\n".join(lines)


async def get_kcal_history(ctx: ToolContext, weeks: int = 4) -> str:
    """kcal eaten per day against the target over the last `weeks` weeks (1–26, default
    4), and each week's total vs its budget (+ = under budget). Unlogged days count
    at target in the weekly totals."""
    h = await tr.get_kcal_history(max(1, min(weeks, 26)), ctx.user)
    lines = []
    for wk in h.weeks:
        sign = "under" if wk.balance >= 0 else "over"
        lines.append(f"Week of {wk.week_start}: {abs(wk.balance)} kcal {sign} budget over "
                     f"{wk.days_so_far} days ({wk.logged_days} logged)")
    lines.append("Days: " + "; ".join(
        f"{x.day} {'—' if x.eaten is None else round(x.eaten)}/{x.adjusted or x.target or '—'}"
        for x in h.days))
    return "\n".join(lines)


async def get_journey(ctx: ToolContext) -> str:
    """The weight-loss journey (the app's 'Resan' page): start, trend weight now, goal,
    when the plan and the current projection reach the goal, what the logged food says
    the user should weigh today, daily burn by formula vs measured from their own
    weigh-ins + logging (and the calibration in use), milestones every 5 kg with plan /
    projected / reached dates, and the open weekly check-in with its suggestion."""
    j = await tr.get_journey(ctx.user)
    if j.start is None:
        return "No weigh-ins yet — the journey starts at the first weigh-in."
    lines = [
        f"Start {j.start.kg:g} kg on {j.start.day} · trend now {j.trend_now_kg:g} kg · "
        f"goal {j.goal_kg} kg at {j.pace_kg_week:g} kg/week",
    ]
    if j.expected:
        lines.append(f"Should weigh today (from logged food): {j.expected[-1].kg:g} kg "
                     f"({sum(p.assumed for p in j.expected)} unlogged days counted at target)")
    lines.append(f"Goal date: plan {j.plan_goal_date or '—'} · projected eating to target "
                 f"{j.projected_goal_date or '—'}")
    if j.formula_burn is not None:
        lines.append(f"Burn: formula {j.formula_burn} · in use {j.calibrated_burn} "
                     f"(calibration {j.tdee_adjust_kcal:+d}) · daily target {j.target_kcal} kcal")
    m = j.measurement
    if m and m.ready:
        lines.append(f"Measured burn {m.burn} kcal/day from {m.weighins} weigh-ins and "
                     f"{m.logged_days} logged days ({m.window_start}–{m.window_end}), trend "
                     f"{m.kg_per_week:+g} kg/week, avg intake {m.avg_intake}")
    elif m:
        lines.append(f"Measured burn not ready: {m.weighins}/{m.needs_weighins} weigh-ins over "
                     f"{m.span_days}/{m.needs_span_days} days, {m.logged_days}/{m.needs_logged_days} "
                     f"logged days in the window (the first 10 days are skipped as water weight)")
    for x in j.milestones[:6]:
        when = (f"reached {x.reached_on}" if x.reached_on
                else f"plan {x.plan_date or '—'}, projected {x.projected_date or '—'}")
        lines.append(f"Milestone {x.kg:g} kg: {when}")
    c = j.checkin
    if c:
        trend = f"{c.trend_change_kg:+g} kg" if c.trend_change_kg is not None else "—"
        lines.append(
            f"Check-in {c.week_start}–{c.week_end}: trend {trend} vs plan {c.plan_change_kg:+g} kg, "
            f"avg intake {c.avg_intake or '—'} on {c.logged_days}/7 logged days"
            + (f"; suggests calibration {c.suggested_adjust:+d} → daily target "
               f"{c.current_target_kcal} → {c.suggested_target_kcal} kcal "
               "(propose_accept_checkin)" if c.suggested_adjust is not None else "; no change suggested")
        )
    mo = j.motivation
    if mo:
        if mo.progress is not None:
            lines.append(f"Progress to goal: {round(mo.progress * 100)} %")
        lines.append(
            f"Streaks: logging {mo.log_streak.current} days (best {mo.log_streak.best}"
            f"{'' if mo.log_streak.alive else '; today not logged yet'}) · weigh-in weeks "
            f"{mo.weigh_streak.current} (best {mo.weigh_streak.best}) · weeks within budget "
            f"{mo.budget_streak.current} (best {mo.budget_streak.best})")
        earned = [x for x in mo.stamps if x.earned_on]
        upcoming = [x for x in mo.stamps if not x.earned_on]
        lines.append("Stamps earned: " + (", ".join(f"{x.id} ({x.earned_on})" for x in earned) or "none yet"))
        if upcoming:
            lines.append("Next stamps: " + ", ".join(
                x.id + (f" at trend {x.target_kg:g} kg" if x.target_kg else "") for x in upcoming[:4]))
        if mo.lowest:
            best = f" · best week {mo.best_week_start}: {mo.best_week_kg:+g} kg" if mo.best_week_start else ""
            lines.append(f"Lowest weigh-in {mo.lowest.kg:g} kg ({mo.lowest.day}){best}")
        pc = mo.postcard
        if pc:
            change = f"{pc.trend_change_kg:+g} kg" if pc.trend_change_kg is not None else "—"
            lines.append(
                f"Last week {pc.week_start}–{pc.week_end}: trend {change}, {pc.logged_days}/7 logged, "
                f"{pc.on_target_days} on target, budget balance {pc.balance if pc.balance is not None else '—'} "
                f"kcal, goal date {pc.goal_date_week_before or '—'} → {pc.goal_date or '—'}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# WRITE tools — propose only
# ---------------------------------------------------------------------------


def _check_slot(slot: str) -> str | None:
    return None if slot in SLOTS else f"slot must be one of {', '.join(SLOTS)}."


async def _resolve_item(conn, it: FoodLogItem) -> tuple[Food, float, str]:
    if it.food_key:
        food = await resolve_food_key(conn, it.food_key)
        if food is None:
            raise ValueError(f"Unknown food_key '{it.food_key}' — search for it again.")
        units = [s.unit for s in food.servings]
        if it.unit not in units:
            raise ValueError(f"{food.name} has no unit '{it.unit}'; use one of: {', '.join(units)}.")
        return food, it.amount, it.unit
    if not it.name or it.kcal_per_100g is None:
        raise ValueError("Each item needs a food_key, or a name and kcal_per_100g for an estimate.")
    if it.unit not in UNITS:
        raise ValueError(f"unit must be one of: {', '.join(UNITS)}.")
    gpu = 1.0 if it.unit == "g" else it.grams_per_unit
    if gpu is None:
        raise ValueError(f"'{it.name}': grams_per_unit is needed for unit '{it.unit}'.")
    [draft] = ground_items([ParsedItem(
        name=it.name, amount=it.amount, unit=it.unit, grams_per_unit=gpu, food_id=None,
        est_kcal_per_100g=it.kcal_per_100g, est_protein_per_100g=it.protein_per_100g or 0,
        est_carbs_per_100g=it.carbs_per_100g or 0, est_fat_per_100g=it.fat_per_100g or 0,
    )], {})
    return draft.food, draft.amount, draft.unit


async def propose_log_foods(
    ctx: ToolContext, slot: str, items: list[FoodLogItem], day: str = "",
) -> Proposal | str:
    """PROPOSE logging foods to a meal (slot = breakfast|lunch|dinner|snack) on `day`
    (YYYY-MM-DD, default today) — what the app's + button does. Prefer foods from
    search_foods / get_recent_foods / lookup_barcode (food_key + amount + one of its
    units, e.g. 2 st, 1 skiva, 2 dl); for something not in the database pass name +
    unit + grams_per_unit + kcal/protein/carbs/fat per 100 g as an estimate. Split a
    meal into its foods (bread, butter, cheese). Nothing is saved until approved."""
    if (bad := _check_slot(slot)) or not items:
        return bad or "Add at least one item."
    try:
        eaten_on = _parse_day(day)
        async with user_tx(ctx.user) as conn:
            resolved = [await _resolve_item(conn, it) for it in items]
    except Exception as e:  # noqa: BLE001
        return f"Error: {_error(e)}"
    sv = _sv(ctx)
    parts, total = [], 0.0
    for food, amount, unit in resolved:
        kcal = totals_for(food, grams_for(food, amount, unit)).kcal
        total += kcal
        parts.append(f"{_portion(food, amount, unit, sv)} {food.name} ({round(kcal)} kcal)")
    summary = _msg(
        ctx,
        f"Log to {_slot(ctx, slot)} on {eaten_on.isoformat()}: {'; '.join(parts)} — {round(total)} kcal",
        f"Logga i {_slot(ctx, slot)} {eaten_on.isoformat()}: {'; '.join(parts)} — {round(total)} kcal",
    )
    return Proposal(kind="food.log", summary=summary, params={
        "eaten_on": eaten_on.isoformat(), "slot": slot, "source": "text",
        "foods": [{"food": f.model_dump(), "amount": a, "unit": u} for f, a, u in resolved],
    })


async def propose_quick_kcal(
    ctx: ToolContext, slot: str, kcal: float, title: str = "", day: str = "",
) -> Proposal | str:
    """PROPOSE a quick kcal entry (just a number and an optional name, no food) to a
    meal — the app's 'Snabb kcal'. Use only when the user gives a bare number."""
    if bad := _check_slot(slot):
        return bad
    if not 0 < kcal <= 10000:
        return "kcal must be between 0 and 10000."
    try:
        eaten_on = _parse_day(day)
    except ValueError as e:
        return f"Error: {e}"
    name = title.strip() or _msg(ctx, "Quick add", "Snabbregistrering")
    return Proposal(
        kind="food.quick",
        summary=_msg(ctx, f"Quick add {round(kcal)} kcal ({name}) to {_slot(ctx, slot)} on {eaten_on}",
                     f"Snabbregistrera {round(kcal)} kcal ({name}) i {_slot(ctx, slot)} {eaten_on}"),
        params={"eaten_on": eaten_on.isoformat(), "slot": slot, "source": "manual",
                "title": name, "manual": {"kcal": kcal}},
    )


async def _entry(ctx: ToolContext, entry_id: str) -> tr.EntryOut | None:
    async with user_tx(ctx.user) as conn:
        row = await conn.fetchrow(
            f"SELECT {tr._ENTRY_COLS} FROM hearth.food_log WHERE id::text = $1", entry_id)
    return tr._entry_out(row) if row else None


async def propose_update_food_entry(
    ctx: ToolContext, entry_id: str, amount: float | None = None, unit: str | None = None,
    slot: str | None = None,
) -> Proposal | str:
    """PROPOSE changing a logged food (entry_id from get_food_day): its amount, its
    unit (one of the food's units) and/or the meal it's in."""
    e = await _entry(ctx, entry_id)
    if e is None:
        return f"No logged food with entry_id {entry_id} — read the day with get_food_day."
    if slot is not None and (bad := _check_slot(slot)):
        return bad
    if e.food is None and (amount is not None or unit is not None):
        return "That is a quick kcal entry; it can only be moved to another meal or removed."
    sv = _sv(ctx)
    new_slot = slot or e.slot
    if e.food is not None:
        new_amount = amount if amount is not None else e.amount
        new_unit = unit or e.unit
        try:
            kcal = totals_for(e.food, grams_for(e.food, new_amount, new_unit)).kcal
        except ValueError as err:
            return f"Error: {err}"
        after = f"{_portion(e.food, new_amount, new_unit, sv)} = {round(kcal)} kcal"
        before = f"{_portion(e.food, e.amount, e.unit, sv)} = {round(e.totals.kcal)} kcal"
        what = f"{e.food.name}: {before} → {after}"
    else:
        what = f"{e.title} ({round(e.totals.kcal)} kcal)"
    if new_slot != e.slot:
        what += f", {_slot(ctx, e.slot)} → {_slot(ctx, new_slot)}"
    return Proposal(
        kind="food.update",
        summary=_msg(ctx, f"Change {what}", f"Ändra {what}"),
        params={"entry_id": entry_id, "amount": amount, "unit": unit, "slot": slot},
    )


async def propose_delete_food_entry(ctx: ToolContext, entry_id: str) -> Proposal | str:
    """PROPOSE removing a logged food (entry_id from get_food_day)."""
    e = await _entry(ctx, entry_id)
    if e is None:
        return f"No logged food with entry_id {entry_id} — read the day with get_food_day."
    name = e.food.name if e.food else e.title
    return Proposal(
        kind="food.delete",
        summary=_msg(ctx, f"Remove {name} ({round(e.totals.kcal)} kcal) from {_slot(ctx, e.slot)} on {e.eaten_on}",
                     f"Ta bort {name} ({round(e.totals.kcal)} kcal) från {_slot(ctx, e.slot)} {e.eaten_on}"),
        params={"entry_id": entry_id},
    )


async def propose_favorite_food(
    ctx: ToolContext, food_key: str, amount: float | None = None, unit: str | None = None,
) -> Proposal | str:
    """PROPOSE saving a food (food_key) as a favourite with its usual portion
    (default: its suggested portion)."""
    async with user_tx(ctx.user) as conn:
        food = await resolve_food_key(conn, food_key)
    if food is None:
        return f"Unknown food_key '{food_key}'."
    unit = unit or food.default_unit
    amount = amount or (100 if unit == "g" else 1)
    if unit not in {s.unit for s in food.servings}:
        return f"{food.name} has no unit '{unit}'."
    return Proposal(
        kind="food.favorite",
        summary=_msg(ctx, f"Save {food.name} ({_portion(food, amount, unit, False)}) as a favourite",
                     f"Spara {food.name} ({_portion(food, amount, unit, True)}) som favorit"),
        params={"food": food.model_dump(), "amount": amount, "unit": unit},
    )


async def propose_edit_food(
    ctx: ToolContext, food_key: str, name: str | None = None, unit: str | None = None,
    grams_per_unit: float | None = None,
) -> Proposal | str:
    """PROPOSE fixing one of the user's foods (food_key from get_food_day's entries,
    recents or favourites): rename it (no amounts in names) and/or add a household
    unit with its weight, e.g. unit="skiva", grams_per_unit=35 for a bread only known
    in grams. Updates every logged entry and favourite with that food; entries whose
    grams are whole/half units switch to the unit. kcal never change."""
    async with user_tx(ctx.user) as conn:
        food = await resolve_food_key(conn, food_key)
    if food is None:
        return f"Unknown food_key '{food_key}'."
    if unit is not None and grams_per_unit is None:
        return "Give grams_per_unit with the unit."
    try:
        new = edited_food(food, name=name, unit=unit, grams=grams_per_unit)
    except (ValueError, KeyError) as e:
        return f"Error: {e}"
    parts = []
    if new.name != food.name:
        parts.append(_msg(ctx, f"rename {food.name} to {new.name}", f"byt namn på {food.name} till {new.name}"))
    if unit:
        label = UNITS[unit][0 if _sv(ctx) else 1]
        parts.append(_msg(ctx, f"add 1 {label} = {grams_per_unit:g} g", f"lägg till 1 {label} = {grams_per_unit:g} g"))
    if not parts:
        return "Nothing to change: give a new name and/or a unit with grams_per_unit."
    text = "; ".join(parts)
    return Proposal(
        kind="food.edit",
        summary=text[0].upper() + text[1:],
        params={"key": food_key, "name": name, "unit": unit, "grams": grams_per_unit},
    )


async def propose_unfavorite_food(ctx: ToolContext, food_key: str) -> Proposal | str:
    """PROPOSE removing a food (food_key) from the favourites."""
    async with user_tx(ctx.user) as conn:
        food = await resolve_food_key(conn, food_key)
    name = food.name if food else food_key
    return Proposal(
        kind="food.unfavorite",
        summary=_msg(ctx, f"Remove {name} from favourites", f"Ta bort {name} från favoriter"),
        params={"key": food_key},
    )


async def propose_create_product(
    ctx: ToolContext,
    name: str,
    kcal_per_100g: float,
    protein_per_100g: float = 0,
    carbs_per_100g: float = 0,
    fat_per_100g: float = 0,
    barcode: str = "",
    brand: str = "",
    package_size: float | None = None,
    portion_size: float | None = None,
    is_drink: bool = False,
) -> Proposal | str:
    """PROPOSE adding the user's own product from a package label (the app's 'Lägg
    till produkten'), e.g. when lookup_barcode found nothing. Values per 100 g (per
    100 ml for drinks); package_size and portion_size in g (ml). With a barcode, the
    next scan finds it; it's searchable either way. After it's applied, search for it
    and log it with propose_log_foods."""
    try:
        body = CustomFoodIn(
            barcode=barcode.strip() or None, name=name, brand=brand.strip() or None,
            kcal=kcal_per_100g, protein_g=protein_per_100g, carbs_g=carbs_per_100g,
            fat_g=fat_per_100g, package_g=package_size, serving_g=portion_size, liquid=is_drink,
        )
    except ValidationError as e:
        return f"Error: {_error(e)}"
    if body.barcode and not valid_barcode(body.barcode):
        return "barcode must be 8–14 digits."
    pack = f", package {package_size:g} {'ml' if is_drink else 'g'}" if package_size else ""
    code = f", barcode {body.barcode}" if body.barcode else ""
    return Proposal(
        kind="food.create_product",
        summary=_msg(ctx, f"Add product {name}: {kcal_per_100g:g} kcal/100 g{pack}{code}",
                     f"Lägg till produkten {name}: {kcal_per_100g:g} kcal/100 g{pack}{code}"),
        params=body.model_dump(),
    )


async def propose_log_weight(ctx: ToolContext, weight_kg: float, day: str = "") -> Proposal | str:
    """PROPOSE logging a weigh-in (kg) for `day` (YYYY-MM-DD, default today). The daily
    kcal target follows the latest weigh-in."""
    try:
        w = tr.WeightIn(logged_on=_parse_day(day), weight_kg=weight_kg)
    except (ValueError, ValidationError) as e:
        return f"Error: {_error(e)}"
    return Proposal(
        kind="weight.log",
        summary=_msg(ctx, f"Log weight {weight_kg:g} kg on {w.logged_on}",
                     f"Logga vikt {weight_kg:g} kg {w.logged_on}"),
        params={"logged_on": w.logged_on.isoformat(), "weight_kg": weight_kg},
    )


async def propose_delete_weight(ctx: ToolContext, day: str) -> Proposal | str:
    """PROPOSE removing the weigh-in on `day` (YYYY-MM-DD)."""
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return "day must be YYYY-MM-DD."
    return Proposal(
        kind="weight.delete",
        summary=_msg(ctx, f"Remove the weigh-in on {d}", f"Ta bort vägningen {d}"),
        params={"logged_on": d.isoformat()},
    )


async def propose_update_goal(
    ctx: ToolContext,
    sex: str | None = None,
    birth_year: int | None = None,
    height_cm: float | None = None,
    weight_kg: float | None = None,
    activity: str | None = None,
    goal_weight_kg: float | None = None,
    weekly_loss_kg: float | None = None,
    kcal_target_override: int | None = None,
    clear_kcal_override: bool = False,
) -> Proposal | str:
    """PROPOSE changing the goal (the app's 'Ditt mål' form); omitted values stay as
    they are. weight_kg logs today's weigh-in, like the form's current weight. The
    summary shows the daily target before → after. Use preview_goal to explore first."""
    try:
        cur = await tr.get_body_profile(ctx.user)
        prof, weight = await _merged_profile(ctx, dict(
            sex=sex, birth_year=birth_year, height_cm=height_cm, weight_kg=weight_kg,
            activity=activity, goal_weight_kg=goal_weight_kg, weekly_loss_kg=weekly_loss_kg,
            kcal_target_override=kcal_target_override, clear_kcal_override=clear_kcal_override,
        ))
        after = await tr.preview_body_profile(
            tr.ProfilePreviewIn(**prof.model_dump(), current_weight_kg=weight), ctx.user)
    except Exception as e:  # noqa: BLE001
        return f"Error: {_error(e)}"
    before_kcal = cur.targets.kcal if cur.targets else None
    after_kcal = after.targets.kcal if after.targets else None
    changed = [f"{k} {v}" for k, v in dict(
        sex=sex, birth_year=birth_year, height_cm=height_cm, weight_kg=weight_kg,
        activity=activity, goal_weight_kg=goal_weight_kg, weekly_loss_kg=weekly_loss_kg,
        kcal_target_override=kcal_target_override).items() if v is not None]
    if clear_kcal_override:
        changed.append("no fixed kcal target")
    target = f" — daily target {before_kcal} → {after_kcal} kcal" if after_kcal else ""
    return Proposal(
        kind="goal.update",
        summary=_msg(ctx, f"Update goal: {', '.join(changed) or 'no changes'}{target}",
                     f"Uppdatera målet: {', '.join(changed) or 'inga ändringar'}{target}"),
        params={"profile": prof.model_dump(), "weight_kg": weight_kg},
    )


# ---------------------------------------------------------------------------
# Executors — run on approval; they call the app's own tracker endpoints.
# ---------------------------------------------------------------------------


async def _exec_food_log(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    out = await tr.create_entries(tr.EntryIn(**p), user)
    kcal = round(sum(e.totals.kcal for e in out))
    return (f"Logged {len(out)} item(s) to {p['slot']} on {p['eaten_on']} ({kcal} kcal).",
            {"entry_ids": ",".join(e.id for e in out)})


async def _exec_food_update(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    patch = tr.EntryPatch(amount=p.get("amount"), unit=p.get("unit"), slot=p.get("slot"))
    e = await tr.update_entry(p["entry_id"], patch, user)
    return f"Updated {e.title}: now {round(e.totals.kcal)} kcal in {e.slot}.", {}


async def _exec_food_delete(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    await tr.delete_entry(p["entry_id"], user)
    return "Removed.", {}


async def _exec_food_favorite(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    hit = await tr.put_favorite(tr.FavoriteIn(**p), user)
    return f"Saved {hit.food.name} as a favourite.", {"food_key": hit.food.key}


async def _exec_food_unfavorite(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    await tr.delete_favorite(p["key"], user)
    return "Removed from favourites.", {}


async def _exec_create_product(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    hit = await tr.create_custom_food(CustomFoodIn(**p), user)
    return (f"Added {hit.food.name} (food_key {hit.food.key}); log it with propose_log_foods.",
            {"food_key": hit.food.key})


async def _exec_weight_log(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    w = await tr.put_weight(tr.WeightIn(**p), user)
    return f"Logged {w.weight_kg:g} kg on {w.logged_on}.", {}


async def _exec_weight_delete(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    await tr.delete_weight(date.fromisoformat(p["logged_on"]), user)
    return f"Removed the weigh-in on {p['logged_on']}.", {}


async def propose_accept_checkin(ctx: ToolContext) -> Proposal | str:
    """PROPOSE using this week's check-in suggestion: calibrate the daily burn to what
    the user's own weigh-ins + logging measured, which changes the daily target."""
    j = await tr.get_journey(ctx.user)
    c = j.checkin
    if c is None or c.suggested_adjust is None:
        return "There's no check-in suggestion right now (see get_journey)."
    return Proposal(
        kind="journey.accept_checkin",
        summary=_msg(
            ctx,
            f"Use the measured burn ({c.measured_burn} kcal/day): calibration {c.suggested_adjust:+d}, "
            f"daily target {c.current_target_kcal} → {c.suggested_target_kcal} kcal",
            f"Använd uppmätt förbrukning ({c.measured_burn} kcal/dag): kalibrering "
            f"{c.suggested_adjust:+d}, dagligt mål {c.current_target_kcal} → {c.suggested_target_kcal} kcal",
        ),
        params={},
    )


async def propose_dismiss_checkin(ctx: ToolContext) -> Proposal | str:
    """PROPOSE closing this week's check-in without changing anything."""
    j = await tr.get_journey(ctx.user)
    if j.checkin is None:
        return "There's no open check-in."
    return Proposal(
        kind="journey.dismiss_checkin",
        summary=_msg(ctx, f"Close the check-in for {j.checkin.week_start}–{j.checkin.week_end} without changes",
                     f"Stäng avstämningen {j.checkin.week_start}–{j.checkin.week_end} utan ändringar"),
        params={},
    )


async def propose_set_calibration(ctx: ToolContext, tdee_adjust_kcal: int) -> Proposal | str:
    """PROPOSE setting the burn calibration directly, in kcal/day added to the formula
    (-1500…1500; 0 = back to the plain formula)."""
    try:
        body = tr.CalibrationIn(tdee_adjust_kcal=tdee_adjust_kcal)
    except ValidationError as e:
        return f"Error: {_error(e)}"
    return Proposal(
        kind="journey.calibration",
        summary=_msg(ctx, f"Set the burn calibration to {body.tdee_adjust_kcal:+d} kcal/day",
                     f"Sätt förbrukningens kalibrering till {body.tdee_adjust_kcal:+d} kcal/dag"),
        params=body.model_dump(),
    )


async def propose_set_day_pace(
    ctx: ToolContext,
    enabled: bool = True,
    day_start: str | None = None,
    day_end: str | None = None,
    breakfast_start: str | None = None,
    breakfast_end: str | None = None,
    lunch_start: str | None = None,
    lunch_end: str | None = None,
    dinner_start: str | None = None,
    dinner_end: str | None = None,
) -> Proposal | str:
    """PROPOSE turning the 'day pace' line on Today on or off and/or changing its
    times ("HH:MM"). Day pace shows how much of the day has passed and about how many
    kcal would be eaten by now if on track, each meal's budget phasing in across its
    window. Omitted times keep their current (or default) values."""
    prof = await tr.get_body_profile(ctx.user)
    base = (prof.day_pace or DayPace()).model_dump()
    changes = dict(day_start=day_start, day_end=day_end, breakfast_start=breakfast_start,
                   breakfast_end=breakfast_end, lunch_start=lunch_start, lunch_end=lunch_end,
                   dinner_start=dinner_start, dinner_end=dinner_end)
    try:
        pace = DayPace(**{**base, **{k: v for k, v in changes.items() if v}, "enabled": enabled})
    except ValidationError as e:
        return f"Error: {_error(e)}"
    times = (f"day {pace.day_start}–{pace.day_end}, breakfast {pace.breakfast_start}–{pace.breakfast_end}, "
             f"lunch {pace.lunch_start}–{pace.lunch_end}, dinner {pace.dinner_start}–{pace.dinner_end}")
    return Proposal(
        kind="pace.set",
        summary=_msg(ctx, f"{'Show' if enabled else 'Hide'} the day pace ({times})",
                     f"{'Visa' if enabled else 'Dölj'} dagens tempo ({times})"),
        params=pace.model_dump(),
    )


async def propose_set_meal_split(
    ctx: ToolContext,
    breakfast: int | None = None,
    lunch: int | None = None,
    dinner: int | None = None,
    snack: int | None = None,
) -> Proposal | str:
    """PROPOSE how the daily kcal target is shared across meals, as whole percents
    that must add up to 100 (0 = the user skips that meal, e.g. lunch=0). Omitted
    meals keep their current share, so give every share when changing more than one."""
    prof = await tr.get_body_profile(ctx.user)
    changes = dict(breakfast=breakfast, lunch=lunch, dinner=dinner, snack=snack)
    try:
        split = tr.MealSplit(**{**prof.meal_split.model_dump(),
                                **{k: v for k, v in changes.items() if v is not None}})
    except ValidationError as e:
        return f"Error: {_error(e)}"
    en = ", ".join(f"{s} {getattr(split, s)} %" for s in SLOTS)
    sv_names = {"breakfast": "frukost", "lunch": "lunch", "dinner": "middag", "snack": "mellanmål"}
    sv = ", ".join(f"{sv_names[s]} {getattr(split, s)} %" for s in SLOTS)
    return Proposal(
        kind="meal_split.set",
        summary=_msg(ctx, f"Share the day's kcal as {en}", f"Fördela dagens kcal: {sv}"),
        params=split.model_dump(),
    )


async def _exec_accept_checkin(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    out = await tr.accept_checkin(user)
    target = f" Daily target is now {out.targets.kcal} kcal." if out.targets else ""
    return f"Calibration set to {out.tdee_adjust_kcal:+d} kcal/day.{target}", {}


async def _exec_dismiss_checkin(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    await tr.dismiss_checkin(user)
    return "Check-in closed.", {}


async def _exec_calibration(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    out = await tr.put_calibration(tr.CalibrationIn(**p), user)
    target = f" Daily target is now {out.targets.kcal} kcal." if out.targets else ""
    return f"Calibration set to {out.tdee_adjust_kcal:+d} kcal/day.{target}", {}


async def _exec_day_pace(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    out = await tr.put_day_pace(DayPace(**p), user)
    return f"Day pace {'on' if out.day_pace and out.day_pace.enabled else 'off'}.", {}


async def _exec_meal_split(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    out = await tr.put_meal_split(tr.MealSplit(**p), user)
    meals = f" Meal budgets: {out.meal_targets}." if out.meal_targets else ""
    return f"Meal split saved.{meals}", {}


async def _exec_goal_update(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    if p.get("weight_kg") is not None:
        await tr.put_weight(tr.WeightIn(logged_on=date.today(), weight_kg=p["weight_kg"]), user)
    out = await tr.put_body_profile(tr.BodyProfileIn(**p["profile"]), user)
    target = f" Daily target is now {out.targets.kcal} kcal." if out.targets else ""
    return f"Goal updated.{target}", {}


async def _exec_food_edit(user: CurrentUser, p: dict) -> tuple[str, dict[str, str]]:
    out = await tr.edit_food(tr.FoodEditIn(**p), user)
    moved = f" {out.converted} entr{'y' if out.converted == 1 else 'ies'} now in {UNITS[p['unit']][1]}." if out.converted else ""
    return f"Updated {out.food.name} in {out.entries} logged entr{'y' if out.entries == 1 else 'ies'}.{moved}", {}


TRACKER_EXECUTORS = {
    "food.edit": _exec_food_edit,
    "food.log": _exec_food_log,
    "food.quick": _exec_food_log,
    "food.update": _exec_food_update,
    "food.delete": _exec_food_delete,
    "food.favorite": _exec_food_favorite,
    "food.unfavorite": _exec_food_unfavorite,
    "food.create_product": _exec_create_product,
    "weight.log": _exec_weight_log,
    "weight.delete": _exec_weight_delete,
    "goal.update": _exec_goal_update,
    "journey.accept_checkin": _exec_accept_checkin,
    "journey.dismiss_checkin": _exec_dismiss_checkin,
    "journey.calibration": _exec_calibration,
    "pace.set": _exec_day_pace,
    "meal_split.set": _exec_meal_split,
}

READ_TOOLS = [
    get_food_day, get_food_week, search_foods, get_recent_foods, get_favorite_foods,
    lookup_barcode, get_goal, preview_goal, get_weights, get_journey, get_week_budget,
    get_kcal_history,
]
WRITE_TOOLS = [
    propose_log_foods, propose_quick_kcal, propose_update_food_entry, propose_delete_food_entry,
    propose_favorite_food, propose_unfavorite_food, propose_create_product, propose_log_weight,
    propose_delete_weight, propose_update_goal, propose_accept_checkin, propose_dismiss_checkin,
    propose_set_calibration, propose_set_day_pace, propose_set_meal_split, propose_edit_food,
]
