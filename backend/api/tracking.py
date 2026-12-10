"""Calorie tracking — body profile + targets, weight log, food log, AI parsing.

Everything here is per user (RLS: user_id = auth.uid()); only the AI credit
check is household-scoped, because the credit ledger is.

A food_log row is ONE food: a snapshot of the food (name, per-100 g values,
servings) plus amount + unit. Grams and totals are always recomputed
server-side from the snapshot. AI logging is propose -> accept: POST
/tracking/parse returns an unsaved draft the user can correct, POST
/tracking/entries saves it as one row per food.
"""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, model_validator

from api.auth import CurrentUser, get_current_user
from api.db import get_current_household_id, service_tx, user_tx
from api.food_catalog import (
    CustomFoodIn, FoodHit, cached_barcode, catalogue_hit, custom_row, favorite_hits, fetch_off,
    food_from_row, merge_hits, recent_hits, search_catalogue, store_food, valid_barcode,
)
from api.food_parse import FoodDraft, Slot, parse_food
from api import journey as jy
from api import motivation as mv
from api import kcal_budget as kb
from api.day_pace import DayPace
from api.nutrition_targets import (
    ACTIVITY_FACTOR, KCAL_FLOOR, MEAL_SPLIT, Activity, Sex, bmr_mifflin, compute_targets, meal_targets,
    planning_weight, weeks_to_goal,
)
from api.servings import Food, Totals, as_whole_units, edited_food, grams_for, sum_totals, totals_for

router = APIRouter(prefix="/tracking", tags=["tracking"])


# ----------------------------------------------------------------------------
# Schemas
# ----------------------------------------------------------------------------


class BodyProfileIn(BaseModel):
    sex: Sex | None = None
    birth_year: int | None = Field(None, ge=1900, le=2100)
    height_cm: float | None = Field(None, ge=100, le=250)
    activity: Activity = "light"
    goal_weight_kg: float | None = Field(None, ge=30, le=300)
    weekly_loss_kg: float = Field(0.5, ge=0, le=1)
    kcal_target_override: int | None = Field(None, ge=800, le=6000)


class MealSplit(BaseModel):
    """Share of the day's kcal per meal, in percent (0 = "I skip that meal")."""
    breakfast: int = Field(MEAL_SPLIT["breakfast"], ge=0, le=100)
    lunch: int = Field(MEAL_SPLIT["lunch"], ge=0, le=100)
    dinner: int = Field(MEAL_SPLIT["dinner"], ge=0, le=100)
    snack: int = Field(MEAL_SPLIT["snack"], ge=0, le=100)

    @model_validator(mode="after")
    def _whole_day(self) -> MealSplit:
        if sum(self.model_dump().values()) != 100:
            raise ValueError("the meal shares must add up to 100 %")
        return self


class TargetsOut(BaseModel):
    kcal: int
    protein_g: int
    carbs_g: int
    fat_g: int
    bmr: int
    tdee: int
    floored: bool


class BodyProfileOut(BodyProfileIn):
    current_weight_kg: float | None = None
    targets: TargetsOut | None = None
    meal_targets: dict[str, int] | None = None
    weeks_to_goal: float | None = None
    # kcal/day added to the formula's burn from the user's own data (accepted
    # weekly check-ins); not part of BodyProfileIn so saving the form keeps it.
    tdee_adjust_kcal: int = 0
    # Opt-in "day pace" settings (None = never set up); also kept out of
    # BodyProfileIn for the same reason.
    day_pace: DayPace | None = None
    # The user's meal split (the default until they change it); kept out of
    # BodyProfileIn like day_pace.
    meal_split: MealSplit = Field(default_factory=MealSplit)


class ProfilePreviewIn(BodyProfileIn):
    current_weight_kg: float | None = Field(None, ge=20, le=400)


class WeightIn(BaseModel):
    logged_on: date
    weight_kg: float = Field(ge=20, le=400)


class WeightOut(BaseModel):
    logged_on: str
    weight_kg: float


class LoggedFoodIn(BaseModel):
    food: Food
    amount: float = Field(gt=0, le=10000)
    unit: str


class EntryIn(BaseModel):
    eaten_on: date
    slot: Slot
    source: str = Field("search", pattern="^(text|photo|manual|recipe|search|barcode)$")
    foods: list[LoggedFoodIn] = []
    # Quick add: no food, kcal (and optionally macros) typed directly.
    manual: Totals | None = None
    title: str | None = Field(None, max_length=200)


class EntryPatch(BaseModel):
    amount: float | None = Field(None, gt=0, le=10000)
    unit: str | None = None
    slot: Slot | None = None


class EntryOut(BaseModel):
    id: str
    eaten_on: str
    slot: Slot
    title: str
    source: str
    food: Food | None
    amount: float | None
    unit: str | None
    grams: float | None
    totals: Totals


class DayOut(BaseModel):
    date: str
    # The day's targets after the weekly budget's catch-up (what the ring counts
    # down from); base_target_kcal is the normal target before it.
    targets: TargetsOut | None
    meal_targets: dict[str, int] | None
    totals: Totals
    entries: list[EntryOut]
    base_target_kcal: int | None = None


class FavoriteIn(BaseModel):
    food: Food
    amount: float = Field(gt=0, le=10000)
    unit: str


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------


def _portion(food: Food, amount: float, unit: str) -> tuple[float, Totals]:
    try:
        grams = grams_for(food, amount, unit)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return grams, totals_for(food, grams)


async def _latest_weight(conn, on_or_before: date) -> float | None:
    v = await conn.fetchval(
        "SELECT weight_kg FROM hearth.weight_log WHERE logged_on <= $1 "
        "ORDER BY logged_on DESC LIMIT 1",
        on_or_before,
    )
    return float(v) if v is not None else None


async def _planning_weight(conn, on: date) -> float | None:
    rows = await conn.fetch(
        "SELECT weight_kg FROM hearth.weight_log WHERE logged_on <= $1 AND logged_on > $2 "
        "ORDER BY logged_on",
        on,
        on - timedelta(days=14),
    )
    return planning_weight([float(r["weight_kg"]) for r in rows])


async def _load_profile(conn, on: date) -> BodyProfileOut:
    prof, adjust = await _profile_row(conn)
    extra = await conn.fetchrow(
        "SELECT day_pace, meal_split FROM hearth.body_profiles WHERE user_id = auth.uid()"
    )
    split = MealSplit(**extra["meal_split"]) if extra and extra["meal_split"] else MealSplit()
    out = _with_targets(
        prof, await _latest_weight(conn, on), on, adjust, await _planning_weight(conn, on), split,
    )
    out.day_pace = DayPace(**extra["day_pace"]) if extra and extra["day_pace"] else None
    return out


async def _profile_row(conn) -> tuple[BodyProfileIn, int]:
    row = await conn.fetchrow(
        "SELECT sex, birth_year, height_cm, activity, goal_weight_kg, weekly_loss_kg, "
        "kcal_target_override, tdee_adjust_kcal FROM hearth.body_profiles WHERE user_id = auth.uid()"
    )
    if row is None:
        return BodyProfileIn(), 0
    return BodyProfileIn(
        sex=row["sex"],
        birth_year=row["birth_year"],
        height_cm=float(row["height_cm"]) if row["height_cm"] is not None else None,
        activity=row["activity"],
        goal_weight_kg=float(row["goal_weight_kg"]) if row["goal_weight_kg"] is not None else None,
        weekly_loss_kg=float(row["weekly_loss_kg"]),
        kcal_target_override=row["kcal_target_override"],
    ), int(row["tdee_adjust_kcal"])


def _with_targets(
    prof: BodyProfileIn, weight: float | None, on: date, tdee_adjust: int = 0,
    plan_weight: float | None = None, split: MealSplit | None = None,
) -> BodyProfileOut:
    """Targets are never stored: every read recomputes them from the profile,
    the latest weigh-in on or before `on`, the age that year and the calibration
    from accepted check-ins, so they follow each new weight and each settings
    change (and the preview uses the same path, so the form can't disagree with Today).
    `plan_weight` (the smoothed planning weight) drives the targets; it falls back to `weight`."""
    out = BodyProfileOut(
        **prof.model_dump(), current_weight_kg=weight, tdee_adjust_kcal=tdee_adjust,
        meal_split=split or MealSplit(),
    )
    plan_weight = plan_weight or weight
    if prof.sex and prof.birth_year and prof.height_cm and plan_weight:
        t = compute_targets(
            sex=prof.sex,
            weight_kg=plan_weight,
            height_cm=prof.height_cm,
            age=on.year - prof.birth_year,
            activity=prof.activity,
            weekly_loss_kg=prof.weekly_loss_kg,
            kcal_override=prof.kcal_target_override,
            goal_weight_kg=prof.goal_weight_kg,
            tdee_adjust=tdee_adjust,
        )
        out.targets = TargetsOut(**t.__dict__)
        out.meal_targets = meal_targets(t.kcal, out.meal_split.model_dump())
        out.weeks_to_goal = weeks_to_goal(plan_weight, prof.goal_weight_kg, prof.weekly_loss_kg)
    return out


def _entry_out(r) -> EntryOut:
    # Rows from the first release (food IS NULL) show as title + stored totals.
    return EntryOut(
        id=r["id"],
        eaten_on=r["eaten_on"].isoformat(),
        slot=r["slot"],
        title=r["title"],
        source=r["source"],
        food=Food(**r["food"]) if r["food"] else None,
        amount=float(r["amount"]) if r["amount"] is not None else None,
        unit=r["unit"],
        grams=float(r["grams"]) if r["grams"] is not None else None,
        totals=Totals(
            kcal=float(r["kcal"]), protein_g=float(r["protein_g"]),
            carbs_g=float(r["carbs_g"]), fat_g=float(r["fat_g"]),
        ),
    )


_ENTRY_COLS = (
    "id::text AS id, eaten_on, slot, title, source, food, amount, unit, grams, "
    "kcal, protein_g, carbs_g, fat_g"
)


# ----------------------------------------------------------------------------
# Profile + weight
# ----------------------------------------------------------------------------


@router.get("/profile", response_model=BodyProfileOut)
async def get_body_profile(user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        return await _load_profile(conn, date.today())


@router.post("/profile/preview", response_model=BodyProfileOut)
async def preview_body_profile(
    body: ProfilePreviewIn, user: CurrentUser = Depends(get_current_user)
):
    """What the targets would be with these values — nothing is saved. Feeds
    the goal form's live calculator."""
    prof = BodyProfileIn(**body.model_dump(exclude={"current_weight_kg"}))
    async with user_tx(user) as conn:
        _, adjust = await _profile_row(conn)
    return _with_targets(prof, body.current_weight_kg, date.today(), adjust)


@router.put("/profile", response_model=BodyProfileOut)
async def put_body_profile(body: BodyProfileIn, user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        await conn.execute(
            """
            INSERT INTO hearth.body_profiles
                (user_id, sex, birth_year, height_cm, activity, goal_weight_kg,
                 weekly_loss_kg, kcal_target_override, updated_at)
            VALUES (auth.uid(), $1, $2, $3, $4, $5, $6, $7, now())
            ON CONFLICT (user_id) DO UPDATE SET
                sex = EXCLUDED.sex, birth_year = EXCLUDED.birth_year,
                height_cm = EXCLUDED.height_cm, activity = EXCLUDED.activity,
                goal_weight_kg = EXCLUDED.goal_weight_kg,
                weekly_loss_kg = EXCLUDED.weekly_loss_kg,
                kcal_target_override = EXCLUDED.kcal_target_override,
                updated_at = now()
            """,
            body.sex, body.birth_year, body.height_cm, body.activity,
            body.goal_weight_kg, body.weekly_loss_kg, body.kcal_target_override,
        )
        return await _load_profile(conn, date.today())


@router.get("/weight", response_model=list[WeightOut])
async def list_weight(
    days: int = Query(90, ge=1, le=730), user: CurrentUser = Depends(get_current_user)
):
    async with user_tx(user) as conn:
        rows = await conn.fetch(
            "SELECT logged_on, weight_kg FROM hearth.weight_log "
            "WHERE logged_on >= $1 ORDER BY logged_on",
            date.today() - timedelta(days=days),
        )
    return [WeightOut(logged_on=r["logged_on"].isoformat(), weight_kg=float(r["weight_kg"]))
            for r in rows]


@router.put("/weight", response_model=WeightOut)
async def put_weight(body: WeightIn, user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        await conn.execute(
            """
            INSERT INTO hearth.weight_log (user_id, logged_on, weight_kg)
            VALUES (auth.uid(), $1, $2)
            ON CONFLICT (user_id, logged_on) DO UPDATE SET weight_kg = EXCLUDED.weight_kg
            """,
            body.logged_on, body.weight_kg,
        )
    return WeightOut(logged_on=body.logged_on.isoformat(), weight_kg=body.weight_kg)


@router.delete("/weight/{logged_on}", status_code=204)
async def delete_weight(logged_on: date, user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        await conn.execute("DELETE FROM hearth.weight_log WHERE logged_on = $1", logged_on)


# ----------------------------------------------------------------------------
# Food log
# ----------------------------------------------------------------------------


@router.get("/day", response_model=DayOut)
async def get_day(
    day: date = Query(..., alias="date"), user: CurrentUser = Depends(get_current_user)
):
    async with user_tx(user) as conn:
        prof = await _load_profile(conn, day)
        rows = await conn.fetch(
            f"SELECT {_ENTRY_COLS} FROM hearth.food_log WHERE eaten_on = $1 ORDER BY created_at",
            day,
        )
        week = await _week(conn, day)
    entries = [_entry_out(r) for r in rows]
    targets, meals = prof.targets, prof.meal_targets
    if targets is not None and week.adjusted is not None and week.adjusted != targets.kcal:
        targets = _targets_at_kcal(prof, day, week.adjusted)
        meals = meal_targets(targets.kcal, prof.meal_split.model_dump())
    return DayOut(
        date=day.isoformat(),
        targets=targets,
        meal_targets=meals,
        totals=sum_totals([e.totals for e in entries]),
        entries=entries,
        base_target_kcal=prof.targets.kcal if prof.targets else None,
    )


@router.get("/days", response_model=dict[str, float])
async def get_days(
    start: date = Query(...), end: date = Query(...),
    user: CurrentUser = Depends(get_current_user),
):
    """kcal per day in [start, end] — feeds the week strip."""
    if (end - start).days > 62:
        raise HTTPException(400, "Range too long")
    async with user_tx(user) as conn:
        rows = await conn.fetch(
            "SELECT eaten_on, sum(kcal) AS kcal FROM hearth.food_log "
            "WHERE eaten_on BETWEEN $1 AND $2 GROUP BY eaten_on",
            start, end,
        )
    return {r["eaten_on"].isoformat(): round(float(r["kcal"]), 1) for r in rows}


# ---- Weekly kcal budget ------------------------------------------------------


class BudgetDayOut(BaseModel):
    day: str
    target: int | None
    eaten: float | None
    adjusted: int | None


class WeekBudgetOut(BaseModel):
    week_start: str
    week_end: str
    days: list[BudgetDayOut]
    budget: int
    eaten_so_far: int
    balance_before: int
    remaining_days: int
    base: int | None
    adjusted: int | None
    floor_limited: bool
    cap_limited: bool
    unabsorbed: int


class HistoryWeekOut(BaseModel):
    week_start: str
    budget: int
    counted: int        # logged kcal + target for unlogged days (as the budget counts them)
    balance: int        # budget - counted over the days so far (+ = under)
    logged_days: int
    days_so_far: int


class KcalHistoryOut(BaseModel):
    days: list[BudgetDayOut]
    weeks: list[HistoryWeekOut]


async def _targets_by_day(conn, days: list[date]) -> dict[date, int | None]:
    """Each day's normal target from its latest weigh-in on or before it (future
    days use today's): one profile read + one weigh-in read for any range."""
    prof, adjust = await _profile_row(conn)
    rows = await conn.fetch("SELECT logged_on, weight_kg FROM hearth.weight_log ORDER BY logged_on")
    weights = [(r["logged_on"], float(r["weight_kg"])) for r in rows]
    today = date.today()
    out: dict[date, int | None] = {}
    for d in days:
        ref = min(d, today)
        w = next((kg for day, kg in reversed(weights) if day <= ref), None)
        recent = [kg for day, kg in weights if ref - timedelta(days=14) < day <= ref]
        t = _with_targets(prof, w, ref, adjust, planning_weight(recent)).targets
        out[d] = t.kcal if t else None
    return out


async def _eaten_by_day(conn, start: date, end: date) -> dict[date, float]:
    rows = await conn.fetch(
        "SELECT eaten_on, sum(kcal) AS kcal FROM hearth.food_log "
        "WHERE eaten_on BETWEEN $1 AND $2 GROUP BY eaten_on",
        start, end,
    )
    return {r["eaten_on"]: float(r["kcal"]) for r in rows}


async def _floor(conn) -> int:
    prof, _ = await _profile_row(conn)
    return KCAL_FLOOR[prof.sex] if prof.sex else 0


async def _week(conn, as_of: date) -> kb.WeekBudget:
    start = kb.monday_of(as_of)
    days = [start + timedelta(days=i) for i in range(7)]
    targets = await _targets_by_day(conn, days)
    eaten = await _eaten_by_day(conn, start, days[-1])
    return kb.week_budget(as_of, targets, eaten, await _floor(conn))


def _targets_at_kcal(prof: BodyProfileOut, day: date, kcal: int) -> TargetsOut:
    """The day's targets with kcal moved to the budget's catch-up value: protein
    stays, fat is its share of the new kcal, carbs take the rest."""
    t = compute_targets(
        sex=prof.sex, weight_kg=prof.current_weight_kg, height_cm=prof.height_cm,  # type: ignore[arg-type]
        age=day.year - prof.birth_year, activity=prof.activity,  # type: ignore[operator]
        weekly_loss_kg=prof.weekly_loss_kg, kcal_override=kcal,
        goal_weight_kg=prof.goal_weight_kg, tdee_adjust=prof.tdee_adjust_kcal,
    )
    return TargetsOut(**t.__dict__)


def _budget_days(w: kb.WeekBudget, until: date | None = None) -> list[BudgetDayOut]:
    return [
        BudgetDayOut(day=x.day.isoformat(), target=x.target, eaten=x.eaten, adjusted=x.adjusted)
        for x in w.days if until is None or x.day <= until
    ]


@router.get("/week", response_model=WeekBudgetOut)
async def get_week(
    day: date = Query(..., alias="date"), user: CurrentUser = Depends(get_current_user),
):
    """The Monday–Sunday kcal budget around `date`: each day's normal and catch-up
    target, what's eaten, the balance carried in and today's adjusted target."""
    async with user_tx(user) as conn:
        w = await _week(conn, day)
    return WeekBudgetOut(
        week_start=w.week_start.isoformat(), week_end=w.week_end.isoformat(),
        days=_budget_days(w), budget=w.budget, eaten_so_far=w.eaten_so_far,
        balance_before=w.balance_before, remaining_days=w.remaining_days, base=w.base,
        adjusted=w.adjusted, floor_limited=w.floor_limited, cap_limited=w.cap_limited,
        unabsorbed=w.unabsorbed,
    )


@router.get("/kcal-history", response_model=KcalHistoryOut)
async def get_kcal_history(
    weeks: int = Query(4, ge=1, le=26), user: CurrentUser = Depends(get_current_user),
):
    """Daily kcal vs target over the last `weeks` weeks (up to today) plus each
    week's total against its budget."""
    today = date.today()
    first = kb.monday_of(today) - timedelta(weeks=weeks - 1)
    all_days = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    async with user_tx(user) as conn:
        targets = await _targets_by_day(conn, all_days)
        eaten = await _eaten_by_day(conn, first, today)
        floor = await _floor(conn)
    days: list[BudgetDayOut] = []
    summary: list[HistoryWeekOut] = []
    for i in range(weeks):
        monday = first + timedelta(weeks=i)
        as_of = min(monday + timedelta(days=6), today)
        w = kb.week_budget(as_of, targets, eaten, floor)
        days += _budget_days(w, until=today)
        so_far = [x for x in w.days if x.day <= as_of and x.target is not None]
        counted = sum(x.eaten if x.eaten is not None else x.target for x in so_far)
        summary.append(HistoryWeekOut(
            week_start=monday.isoformat(), budget=w.budget,
            counted=round(counted), balance=round(sum(x.target for x in so_far) - counted),
            logged_days=sum(1 for x in so_far if x.eaten is not None), days_so_far=len(so_far),
        ))
    return KcalHistoryOut(days=days, weeks=summary)


@router.post("/parse", response_model=FoodDraft)
async def parse_endpoint(
    text: str = Form(""),
    slot: Slot = Form("snack"),
    locale: str = Form("en"),
    files: list[UploadFile] | None = File(None),
    household_id: str = Depends(get_current_household_id),
):
    from api.credits import debit, require_credits

    images: list[bytes] = []
    for f in (files or [])[:3]:
        data = await f.read()
        if data:
            images.append(data)
    if not text.strip() and not images:
        raise HTTPException(400, "Describe what you ate or add a photo.")

    await require_credits(household_id, "food_log")
    try:
        draft = await parse_food(text, images, default_slot=slot, locale=locale)
    except Exception as e:
        raise HTTPException(500, f"Food logging failed: {e}")
    await debit(household_id, "food_log")
    if not draft.items:
        raise HTTPException(422, "Couldn't find any food in that — try describing it.")
    return draft


@router.post("/entries", response_model=list[EntryOut], status_code=201)
async def create_entries(body: EntryIn, user: CurrentUser = Depends(get_current_user)):
    """One row per food; a quick add (manual) is a single food-less row."""
    rows_in: list[tuple] = []
    for f in body.foods:
        grams, t = _portion(f.food, f.amount, f.unit)
        rows_in.append((f.food.name, f.food.model_dump(), f.amount, f.unit, grams, t))
    if body.manual is not None and not body.foods:
        rows_in.append(((body.title or "Snabbregistrering").strip(), None, None, None, None,
                        body.manual))
    if not rows_in:
        raise HTTPException(400, "An entry needs foods or manual totals.")

    out: list[EntryOut] = []
    async with user_tx(user) as conn:
        for title, food, amount, unit, grams, t in rows_in:
            row = await conn.fetchrow(
                f"""
                INSERT INTO hearth.food_log
                    (user_id, eaten_on, slot, title, food, amount, unit, grams,
                     kcal, protein_g, carbs_g, fat_g, source)
                VALUES (auth.uid(), $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                RETURNING {_ENTRY_COLS}
                """,
                body.eaten_on, body.slot, title, food, amount, unit, grams,
                t.kcal, t.protein_g, t.carbs_g, t.fat_g, body.source,
            )
            out.append(_entry_out(row))
    return out


class FoodEditIn(BaseModel):
    key: str
    name: str | None = Field(None, max_length=120)
    unit: str | None = None
    grams: float | None = Field(None, gt=0, le=3000)


class FoodEditOut(BaseModel):
    food: Food
    entries: int
    converted: int


@router.put("/foods/edit", response_model=FoodEditOut)
async def edit_food(body: FoodEditIn, user: CurrentUser = Depends(get_current_user)):
    """Rename one of the user's foods and/or add a household unit with its weight
    (skiva = 35 g). Rewrites the snapshot in every logged entry and favourite with
    that key, so recents, search history and favourites offer it from now on;
    entries whose grams are a whole or half number of the new unit switch to it.
    Grams, and so kcal, never change."""
    if body.unit is not None and body.grams is None:
        raise HTTPException(422, "Give the grams per unit.")
    async with user_tx(user) as conn:
        rows = await conn.fetch(
            "SELECT id::text, food, title, grams FROM hearth.food_log "
            "WHERE food->>'key' = $1 ORDER BY created_at DESC", body.key)
        fav = await conn.fetchval("SELECT food FROM hearth.food_favorites WHERE food_key = $1", body.key)
        if not rows and fav is None:
            raise HTTPException(404, "You haven't logged that food.")
        try:
            new = edited_food(Food(**(rows[0]["food"] if rows else fav)),
                              name=body.name, unit=body.unit, grams=body.grams)
        except (ValueError, KeyError) as e:
            raise HTTPException(422, str(e)) from e
        snap = new.model_dump()
        unit_g = next((s.grams for s in new.servings if s.unit == body.unit), None)
        converted = 0
        for r in rows:
            old_name = Food(**r["food"]).name
            title = new.name if r["title"] == old_name else r["title"]
            n = as_whole_units(float(r["grams"]), unit_g) if unit_g and r["grams"] else None
            if n is not None:
                converted += 1
                await conn.execute(
                    "UPDATE hearth.food_log SET food = $2, title = $3, amount = $4, unit = $5 WHERE id = $1::uuid",
                    r["id"], snap, title, n, body.unit)
            else:
                await conn.execute("UPDATE hearth.food_log SET food = $2, title = $3 WHERE id = $1::uuid",
                                   r["id"], snap, title)
        await conn.execute("UPDATE hearth.food_favorites SET food = $2 WHERE food_key = $1", body.key, snap)
    return FoodEditOut(food=new, entries=len(rows), converted=converted)


@router.patch("/entries/{entry_id}", response_model=EntryOut)
async def update_entry(
    entry_id: str, body: EntryPatch, user: CurrentUser = Depends(get_current_user)
):
    async with user_tx(user) as conn:
        row = await conn.fetchrow(
            f"SELECT {_ENTRY_COLS} FROM hearth.food_log WHERE id = $1::uuid", entry_id
        )
        if row is None:
            raise HTTPException(404, "Entry not found")
        cur = _entry_out(row)
        slot = body.slot or cur.slot
        if cur.food is None or (body.amount is None and body.unit is None):
            updated = await conn.fetchrow(
                f"UPDATE hearth.food_log SET slot = $2 WHERE id = $1::uuid RETURNING {_ENTRY_COLS}",
                entry_id, slot,
            )
            return _entry_out(updated)
        amount = body.amount if body.amount is not None else cur.amount or 0
        unit = body.unit or cur.unit or "g"
        grams, t = _portion(cur.food, amount, unit)
        updated = await conn.fetchrow(
            f"""
            UPDATE hearth.food_log SET slot = $2, amount = $3, unit = $4, grams = $5,
                kcal = $6, protein_g = $7, carbs_g = $8, fat_g = $9
            WHERE id = $1::uuid
            RETURNING {_ENTRY_COLS}
            """,
            entry_id, slot, amount, unit, grams, t.kcal, t.protein_g, t.carbs_g, t.fat_g,
        )
    return _entry_out(updated)


@router.delete("/entries/{entry_id}", status_code=204)
async def delete_entry(entry_id: str, user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        res = await conn.execute("DELETE FROM hearth.food_log WHERE id = $1::uuid", entry_id)
    if res.endswith(" 0"):
        raise HTTPException(404, "Entry not found")


# ----------------------------------------------------------------------------
# Finding foods: search, recents, favourites, barcode
# ----------------------------------------------------------------------------


@router.get("/foods/search", response_model=list[FoodHit])
async def search_foods(
    q: str = Query(..., min_length=1, max_length=80),
    locale: str = Query("sv"),
    user: CurrentUser = Depends(get_current_user),
):
    async with user_tx(user) as conn:
        history = await recent_hits(conn, q, limit=5)
        catalogue = await search_catalogue(conn, q, limit=30, locale=locale)
        favs = {h.food.key for h in await favorite_hits(conn)}
    return merge_hits(history, catalogue, favs)


@router.get("/foods/recent", response_model=list[FoodHit])
async def recent_foods(user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        hits = await recent_hits(conn, limit=30)
        favs = {h.food.key for h in await favorite_hits(conn)}
    for h in hits:
        h.favorite = h.food.key in favs
    return hits


@router.get("/favorites", response_model=list[FoodHit])
async def list_favorites(user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        return await favorite_hits(conn)


@router.put("/favorites", response_model=FoodHit)
async def put_favorite(body: FavoriteIn, user: CurrentUser = Depends(get_current_user)):
    _portion(body.food, body.amount, body.unit)
    async with user_tx(user) as conn:
        await conn.execute(
            """
            INSERT INTO hearth.food_favorites (user_id, food_key, food, amount, unit)
            VALUES (auth.uid(), $1, $2, $3, $4)
            ON CONFLICT (user_id, food_key) DO UPDATE SET
                food = EXCLUDED.food, amount = EXCLUDED.amount, unit = EXCLUDED.unit
            """,
            body.food.key, body.food.model_dump(), body.amount, body.unit,
        )
    return FoodHit(food=body.food, amount=body.amount, unit=body.unit, favorite=True)


@router.delete("/favorites", status_code=204)
async def delete_favorite(key: str = Query(...), user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        await conn.execute("DELETE FROM hearth.food_favorites WHERE food_key = $1", key)


@router.get("/barcode/{code}", response_model=FoodHit)
async def barcode_lookup(code: str, user: CurrentUser = Depends(get_current_user)):
    """Catalogue first (hand-entered products, then the Open Food Facts cache);
    a miss asks Open Food Facts and caches the product."""
    if not valid_barcode(code):
        raise HTTPException(400, "Not a barcode")
    async with service_tx() as conn:
        row = await cached_barcode(conn, code)
    if row is None:
        try:
            product = await fetch_off(code)
        except Exception as e:
            raise HTTPException(502, f"Open Food Facts lookup failed: {e}")
        if product is None:
            raise HTTPException(404, "Product not found")
        async with service_tx() as conn:
            row = await store_food(conn, "off", product)
    hit = catalogue_hit(food_from_row(row))
    async with user_tx(user) as conn:
        hit.favorite = hit.food.key in {h.food.key for h in await favorite_hits(conn)}
    return hit


@router.post("/foods/custom", response_model=FoodHit, status_code=201)
async def create_custom_food(body: CustomFoodIn, user: CurrentUser = Depends(get_current_user)):
    """A product typed in from its label. With a barcode, the next scan of it
    finds this; either way it shows up in search."""
    if body.barcode is not None and not valid_barcode(body.barcode):
        raise HTTPException(400, "Not a barcode")
    async with service_tx() as conn:
        row = await store_food(conn, "custom", custom_row(body), created_by=user.user_id)
    return catalogue_hit(food_from_row(row))


# ----------------------------------------------------------------------------
# Journey: plan / expected / trend lines, measured burn, milestones, check-in
# ----------------------------------------------------------------------------


class PointOut(BaseModel):
    day: str
    kg: float
    assumed: bool = False


class MeasurementOut(BaseModel):
    ready: bool
    burn: int | None
    avg_intake: int | None
    kg_per_week: float | None
    weighins: int
    logged_days: int
    span_days: int
    window_start: str
    window_end: str
    needs_weighins: int = jy.MIN_WEIGHINS
    needs_logged_days: int = jy.MIN_LOGGED_DAYS
    needs_span_days: int = jy.MIN_SPAN_DAYS


class MilestoneOut(BaseModel):
    kg: float
    plan_date: str | None
    projected_date: str | None
    reached_on: str | None


class CheckinOut(BaseModel):
    week_start: str
    week_end: str
    trend_change_kg: float | None
    plan_change_kg: float
    avg_intake: int | None
    logged_days: int
    measured_burn: int | None
    formula_burn: int
    current_adjust: int
    suggested_adjust: int | None
    current_target_kcal: int | None
    suggested_target_kcal: int | None


class StampOut(BaseModel):
    id: str
    kind: str
    value: float
    earned_on: str | None
    target_kg: float | None


class StreakOut(BaseModel):
    current: int
    best: int
    alive: bool


class PostcardOut(BaseModel):
    week_start: str
    week_end: str
    trend_change_kg: float | None
    lost_total_kg: float | None
    logged_days: int
    on_target_days: int
    best_day: str | None
    balance: int | None
    goal_date: str | None
    goal_date_week_before: str | None
    stamps: list[str]


class MotivationOut(BaseModel):
    stamps: list[StampOut]
    log_streak: StreakOut
    weigh_streak: StreakOut
    budget_streak: StreakOut
    lowest: PointOut | None
    best_week_start: str | None
    best_week_kg: float | None
    progress: float | None
    postcard: PostcardOut | None


class WeekBalanceOut(BaseModel):
    week_start: str
    net: int
    logged_days: int


class EnergyBalanceOut(BaseModel):
    banked: int
    given_back: int
    net: int
    net_kg: float
    logged_days: int
    unlogged_days: int
    off_days: int
    weeks: list[WeekBalanceOut]


class JourneyOut(BaseModel):
    start: PointOut | None
    goal_kg: float | None
    pace_kg_week: float
    trend_now_kg: float | None
    formula_burn: int | None
    calibrated_burn: int | None
    tdee_adjust_kcal: int
    target_kcal: int | None
    measurement: MeasurementOut | None
    plan: list[PointOut]
    expected: list[PointOut]
    projection: list[PointOut]
    weights: list[PointOut]
    trend: list[PointOut]
    milestones: list[MilestoneOut]
    plan_goal_date: str | None
    projected_goal_date: str | None
    checkin: CheckinOut | None
    motivation: MotivationOut | None = None
    balance: EnergyBalanceOut | None = None


class CalibrationIn(BaseModel):
    tdee_adjust_kcal: int = Field(ge=-1500, le=1500)


def _pt(p: jy.Point) -> PointOut:
    return PointOut(day=p.day.isoformat(), kg=p.kg, assumed=p.assumed)


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


async def _journey(conn, today: date) -> JourneyOut:
    prof, adjust = await _profile_row(conn)
    handled = await conn.fetchval(
        "SELECT checkin_handled_week FROM hearth.body_profiles WHERE user_id = auth.uid()")
    wrows = await conn.fetch("SELECT logged_on, weight_kg FROM hearth.weight_log ORDER BY logged_on")
    weights = [jy.Point(r["logged_on"], float(r["weight_kg"])) for r in wrows]
    irows = await conn.fetch("SELECT eaten_on, sum(kcal) AS kcal FROM hearth.food_log GROUP BY eaten_on")
    intake = {r["eaten_on"]: float(r["kcal"]) for r in irows}

    out = JourneyOut(
        start=None, goal_kg=prof.goal_weight_kg, pace_kg_week=prof.weekly_loss_kg,
        trend_now_kg=None, formula_burn=None, calibrated_burn=None, tdee_adjust_kcal=adjust,
        target_kcal=None, measurement=None, plan=[], expected=[], projection=[], weights=[],
        trend=[], milestones=[], plan_goal_date=None, projected_goal_date=None, checkin=None,
    )
    if not weights:
        return out
    start = weights[0]
    trend = jy.trend_line(weights)
    now_kg = trend[-1].kg
    m = jy.measure_burn(weights, intake, today, start.day)
    out.start, out.trend_now_kg = _pt(start), now_kg
    out.weights, out.trend = [_pt(p) for p in weights], [_pt(p) for p in trend]
    out.measurement = MeasurementOut(
        ready=m.ready, burn=m.burn, avg_intake=m.avg_intake, kg_per_week=m.kg_per_week,
        weighins=m.weighins, logged_days=m.logged_days, span_days=m.span_days,
        window_start=m.window_start.isoformat(), window_end=m.window_end.isoformat(),
    )
    plan = jy.plan_line(start, prof.goal_weight_kg, prof.weekly_loss_kg, today + timedelta(weeks=520))
    out.plan = [_pt(p) for p in plan]
    if prof.goal_weight_kg is not None and plan[-1].kg <= prof.goal_weight_kg:
        out.plan_goal_date = plan[-1].day.isoformat()
    out.milestones = [
        MilestoneOut(kg=x.kg, plan_date=_iso(x.plan_date), projected_date=_iso(x.projected_date),
                     reached_on=_iso(x.reached_on))
        for x in jy.milestones(start, prof.goal_weight_kg, prof.weekly_loss_kg, trend, today)
    ]
    out.motivation = await _motivation(conn, today, start, prof.goal_weight_kg, weights, trend, intake)
    if not (prof.sex and prof.birth_year and prof.height_cm):
        return out

    sex, height, age = prof.sex, prof.height_cm, today.year - prof.birth_year

    def formula(w: float) -> float:
        return bmr_mifflin(sex, w, height, age) * ACTIVITY_FACTOR[prof.activity]

    def target_with(w: float, adj: int) -> int:
        return compute_targets(
            sex=sex, weight_kg=w, height_cm=height, age=age, activity=prof.activity,
            weekly_loss_kg=prof.weekly_loss_kg, kcal_override=prof.kcal_target_override,
            goal_weight_kg=prof.goal_weight_kg, tdee_adjust=adj,
        ).kcal

    def burn(w: float) -> float:
        return formula(w) + adjust

    def target(w: float) -> float:
        return target_with(w, adjust)

    expected = jy.expected_line(start, today, intake, burn, target)
    projection = jy.project_to_goal(expected[-1], prof.goal_weight_kg, burn, target)
    out.expected, out.projection = [_pt(p) for p in expected], [_pt(p) for p in projection]
    bal = jy.energy_balance(expected, intake, burn, today)
    out.balance = EnergyBalanceOut(
        banked=bal.banked, given_back=bal.given_back, net=bal.net,
        net_kg=round(bal.net / jy.KCAL_PER_KG, 2), logged_days=bal.logged_days,
        unlogged_days=bal.unlogged_days, off_days=bal.off_days,
        weeks=[WeekBalanceOut(week_start=w.week_start.isoformat(), net=w.net, logged_days=w.logged_days)
               for w in bal.weeks],
    )
    if prof.goal_weight_kg is not None and projection[-1].kg <= prof.goal_weight_kg:
        out.projected_goal_date = projection[-1].day.isoformat()
    out.formula_burn, out.calibrated_burn = round(formula(now_kg)), round(burn(now_kg))
    out.target_kcal = target_with(now_kg, adjust)

    c = jy.weekly_checkin(today, trend, weights, intake, start.day, prof.weekly_loss_kg,
                          formula_burn=formula(now_kg), current_adjust=adjust)
    if c is not None and c.week_start != handled:
        out.checkin = CheckinOut(
            week_start=c.week_start.isoformat(), week_end=c.week_end.isoformat(),
            trend_change_kg=c.trend_change_kg, plan_change_kg=c.plan_change_kg,
            avg_intake=c.avg_intake, logged_days=c.logged_days,
            measured_burn=c.measurement.burn, formula_burn=round(formula(now_kg)),
            current_adjust=adjust, suggested_adjust=c.suggested_adjust,
            current_target_kcal=out.target_kcal,
            suggested_target_kcal=(target_with(now_kg, c.suggested_adjust)
                                   if c.suggested_adjust is not None else None),
        )
    return out


async def _motivation(
    conn, today: date, start: jy.Point, goal_kg: float | None, weights: list[jy.Point],
    trend: list[jy.Point], intake: dict[date, float],
) -> MotivationOut:
    """Stamps, streaks, records and last week's postcard (api.motivation). Weeks
    are scored like the kcal history: unlogged days count as on target."""
    first = kb.monday_of(min(start.day, min(intake, default=start.day)))
    all_days = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    targets = await _targets_by_day(conn, all_days)
    floor = await _floor(conn)
    weeks: list[mv.WeekResult] = []
    monday = first
    while monday + timedelta(days=6) < today:
        w = kb.week_budget(monday + timedelta(days=6), targets, intake, floor)
        counted = [(x.target, x.eaten if x.eaten is not None else x.target) for x in w.days if x.target]
        weeks.append(mv.WeekResult(monday, round(sum(t - c for t, c in counted)),
                                   sum(1 for x in w.days if x.eaten is not None)))
        monday += timedelta(weeks=1)
    m = mv.motivation(today, start, goal_kg, weights, trend, intake, targets, weeks)

    def streak(x: mv.Streak) -> StreakOut:
        return StreakOut(current=x.current, best=x.best, alive=x.alive)

    p = m.postcard
    return MotivationOut(
        stamps=[StampOut(id=x.id, kind=x.kind, value=x.value, earned_on=_iso(x.earned_on),
                         target_kg=x.target_kg) for x in m.stamps],
        log_streak=streak(m.log_streak), weigh_streak=streak(m.weigh_streak),
        budget_streak=streak(m.budget_streak),
        lowest=_pt(m.lowest) if m.lowest else None,
        best_week_start=_iso(m.best_week[0]) if m.best_week else None,
        best_week_kg=m.best_week[1] if m.best_week else None,
        progress=round(m.progress, 4) if m.progress is not None else None,
        postcard=PostcardOut(
            week_start=p.week_start.isoformat(), week_end=p.week_end.isoformat(),
            trend_change_kg=p.trend_change_kg, lost_total_kg=p.lost_total_kg,
            logged_days=p.logged_days, on_target_days=p.on_target_days, best_day=_iso(p.best_day),
            balance=p.balance, goal_date=_iso(p.goal_date),
            goal_date_week_before=_iso(p.goal_date_week_before), stamps=p.stamps,
        ) if p else None,
    )


@router.get("/journey", response_model=JourneyOut)
async def get_journey(user: CurrentUser = Depends(get_current_user)):
    """The whole weight-loss journey: plan, expected (from logged intake) and
    projected weight, weigh-ins + trend, measured burn, milestones and the open
    weekly check-in."""
    async with user_tx(user) as conn:
        return await _journey(conn, date.today())


@router.post("/checkin/accept", response_model=BodyProfileOut)
async def accept_checkin(user: CurrentUser = Depends(get_current_user)):
    """Use the check-in's suggested calibration and close this week's check-in."""
    async with user_tx(user) as conn:
        j = await _journey(conn, date.today())
        if j.checkin is None or j.checkin.suggested_adjust is None:
            raise HTTPException(409, "There is no check-in suggestion to accept.")
        await conn.execute(
            "UPDATE hearth.body_profiles SET tdee_adjust_kcal = $1, checkin_handled_week = $2 "
            "WHERE user_id = auth.uid()",
            j.checkin.suggested_adjust, date.fromisoformat(j.checkin.week_start),
        )
        return await _load_profile(conn, date.today())


@router.post("/checkin/dismiss", status_code=204)
async def dismiss_checkin(user: CurrentUser = Depends(get_current_user)):
    """Close this week's check-in without changing anything."""
    async with user_tx(user) as conn:
        j = await _journey(conn, date.today())
        if j.checkin is not None:
            await conn.execute(
                "UPDATE hearth.body_profiles SET checkin_handled_week = $1 WHERE user_id = auth.uid()",
                date.fromisoformat(j.checkin.week_start),
            )


@router.put("/calibration", response_model=BodyProfileOut)
async def put_calibration(body: CalibrationIn, user: CurrentUser = Depends(get_current_user)):
    """Set the burn calibration directly (0 = back to the plain formula)."""
    async with user_tx(user) as conn:
        res = await conn.execute(
            "UPDATE hearth.body_profiles SET tdee_adjust_kcal = $1 WHERE user_id = auth.uid()",
            body.tdee_adjust_kcal,
        )
        if res.endswith(" 0"):
            raise HTTPException(409, "Set up your goal first.")
        return await _load_profile(conn, date.today())


@router.put("/pace", response_model=BodyProfileOut)
async def put_day_pace(body: DayPace, user: CurrentUser = Depends(get_current_user)):
    """Turn the day-pace line on or off and set its meal times."""
    async with user_tx(user) as conn:
        res = await conn.execute(
            "UPDATE hearth.body_profiles SET day_pace = $1 WHERE user_id = auth.uid()",
            body.model_dump(),
        )
        if res.endswith(" 0"):
            raise HTTPException(409, "Set up your goal first.")
        return await _load_profile(conn, date.today())


@router.put("/meal-split", response_model=BodyProfileOut)
async def put_meal_split(body: MealSplit, user: CurrentUser = Depends(get_current_user)):
    """Set how the day's kcal is shared across breakfast, lunch, dinner and snacks."""
    async with user_tx(user) as conn:
        res = await conn.execute(
            "UPDATE hearth.body_profiles SET meal_split = $1 WHERE user_id = auth.uid()",
            body.model_dump(),
        )
        if res.endswith(" 0"):
            raise HTTPException(409, "Set up your goal first.")
        return await _load_profile(conn, date.today())
