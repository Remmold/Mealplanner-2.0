"""Calorie tracking — body profile + targets, weight log, food log, AI parsing.

Everything here is per user (RLS: user_id = auth.uid()); only the AI credit
check is household-scoped, because the credit ledger is.

Logging is propose -> accept: POST /tracking/parse returns an unsaved draft the
user can correct, POST /tracking/entries saves it. Entry totals are always
recomputed server-side from items × grams.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from api.auth import CurrentUser, get_current_user
from api.db import get_current_household_id, user_tx
from api.food_parse import DraftItem, FoodDraft, Slot, parse_food
from api.nutrition_targets import Activity, Sex, compute_targets, weeks_to_goal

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
    weeks_to_goal: float | None = None


class WeightIn(BaseModel):
    logged_on: date
    weight_kg: float = Field(ge=20, le=400)


class WeightOut(BaseModel):
    logged_on: str
    weight_kg: float


class Totals(BaseModel):
    kcal: float = 0
    protein_g: float = 0
    carbs_g: float = 0
    fat_g: float = 0


class EntryIn(BaseModel):
    eaten_on: date
    slot: Slot
    title: str = Field(min_length=1, max_length=200)
    source: str = Field("text", pattern="^(text|photo|manual|recipe)$")
    items: list[DraftItem] = []
    # Manual quick-add: no items, totals typed directly.
    manual: Totals | None = None


class EntryOut(BaseModel):
    id: str
    eaten_on: str
    slot: Slot
    title: str
    source: str
    items: list[DraftItem]
    totals: Totals


class DayOut(BaseModel):
    date: str
    targets: TargetsOut | None
    totals: Totals
    entries: list[EntryOut]


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------


def _totals_for(items: list[DraftItem]) -> Totals:
    t = Totals()
    for it in items:
        f = it.grams / 100
        t.kcal += it.per100.kcal * f
        t.protein_g += it.per100.protein_g * f
        t.carbs_g += it.per100.carbs_g * f
        t.fat_g += it.per100.fat_g * f
    return Totals(**{k: round(v, 1) for k, v in t.model_dump().items()})


async def _latest_weight(conn, on_or_before: date) -> float | None:
    v = await conn.fetchval(
        "SELECT weight_kg FROM hearth.weight_log WHERE logged_on <= $1 "
        "ORDER BY logged_on DESC LIMIT 1",
        on_or_before,
    )
    return float(v) if v is not None else None


async def _load_profile(conn, on: date) -> BodyProfileOut:
    row = await conn.fetchrow(
        "SELECT sex, birth_year, height_cm, activity, goal_weight_kg, weekly_loss_kg, "
        "kcal_target_override FROM hearth.body_profiles WHERE user_id = auth.uid()"
    )
    prof = BodyProfileIn() if row is None else BodyProfileIn(
        sex=row["sex"],
        birth_year=row["birth_year"],
        height_cm=float(row["height_cm"]) if row["height_cm"] is not None else None,
        activity=row["activity"],
        goal_weight_kg=float(row["goal_weight_kg"]) if row["goal_weight_kg"] is not None else None,
        weekly_loss_kg=float(row["weekly_loss_kg"]),
        kcal_target_override=row["kcal_target_override"],
    )
    weight = await _latest_weight(conn, on)
    out = BodyProfileOut(**prof.model_dump(), current_weight_kg=weight)
    if prof.sex and prof.birth_year and prof.height_cm and weight:
        t = compute_targets(
            sex=prof.sex,
            weight_kg=weight,
            height_cm=prof.height_cm,
            age=on.year - prof.birth_year,
            activity=prof.activity,
            weekly_loss_kg=prof.weekly_loss_kg,
            kcal_override=prof.kcal_target_override,
        )
        out.targets = TargetsOut(**t.__dict__)
        out.weeks_to_goal = weeks_to_goal(weight, prof.goal_weight_kg, prof.weekly_loss_kg)
    return out


def _entry_out(r) -> EntryOut:
    items = r["items"]
    if isinstance(items, str):
        items = json.loads(items)
    return EntryOut(
        id=r["id"],
        eaten_on=r["eaten_on"].isoformat(),
        slot=r["slot"],
        title=r["title"],
        source=r["source"],
        items=[DraftItem(**i) for i in items],
        totals=Totals(
            kcal=float(r["kcal"]), protein_g=float(r["protein_g"]),
            carbs_g=float(r["carbs_g"]), fat_g=float(r["fat_g"]),
        ),
    )


_ENTRY_COLS = (
    "id::text AS id, eaten_on, slot, title, source, items, kcal, protein_g, carbs_g, fat_g"
)


# ----------------------------------------------------------------------------
# Profile + weight
# ----------------------------------------------------------------------------


@router.get("/profile", response_model=BodyProfileOut)
async def get_body_profile(user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        return await _load_profile(conn, date.today())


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
    entries = [_entry_out(r) for r in rows]
    totals = Totals(
        kcal=round(sum(e.totals.kcal for e in entries), 1),
        protein_g=round(sum(e.totals.protein_g for e in entries), 1),
        carbs_g=round(sum(e.totals.carbs_g for e in entries), 1),
        fat_g=round(sum(e.totals.fat_g for e in entries), 1),
    )
    return DayOut(date=day.isoformat(), targets=prof.targets, totals=totals, entries=entries)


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


@router.post("/entries", response_model=EntryOut, status_code=201)
async def create_entry(body: EntryIn, user: CurrentUser = Depends(get_current_user)):
    if body.items:
        totals = _totals_for(body.items)
    elif body.manual is not None:
        totals = body.manual
    else:
        raise HTTPException(400, "An entry needs items or manual totals.")
    async with user_tx(user) as conn:
        row = await conn.fetchrow(
            f"""
            INSERT INTO hearth.food_log
                (user_id, eaten_on, slot, title, items, kcal, protein_g, carbs_g, fat_g, source)
            VALUES (auth.uid(), $1, $2, $3, $4::jsonb, $5, $6, $7, $8, $9)
            RETURNING {_ENTRY_COLS}
            """,
            body.eaten_on, body.slot, body.title.strip(),
            json.dumps([i.model_dump() for i in body.items]),
            totals.kcal, totals.protein_g, totals.carbs_g, totals.fat_g, body.source,
        )
    return _entry_out(row)


@router.delete("/entries/{entry_id}", status_code=204)
async def delete_entry(entry_id: str, user: CurrentUser = Depends(get_current_user)):
    async with user_tx(user) as conn:
        res = await conn.execute("DELETE FROM hearth.food_log WHERE id = $1::uuid", entry_id)
    if res.endswith(" 0"):
        raise HTTPException(404, "Entry not found")
