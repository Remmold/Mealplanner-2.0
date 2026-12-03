"""Day pace: how much of the day has passed and how many kcal the user would have
eaten by now if on track (pure functions, no I/O).

Each meal's budget phases in linearly across that meal's window (none before it
starts, all of it once it ends), and the snack budget is spread over the whole
waking day. At 15:00 with the defaults that's breakfast + lunch + 8/15 of the
snack budget. The meal budgets passed in are the day's (already adjusted by the
weekly budget), so the pace follows the same targets as the ring.

The frontend mirrors `expected_kcal` (frontend/src/lib/dayPace.ts) so the line
moves every minute without a refetch; tests/test_day_pace.py pins the maths.
"""

from __future__ import annotations

from datetime import time

from pydantic import BaseModel, Field, model_validator

_HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class DayPace(BaseModel):
    enabled: bool = True
    day_start: str = Field("07:00", pattern=_HHMM)
    day_end: str = Field("22:00", pattern=_HHMM)
    breakfast_start: str = Field("07:00", pattern=_HHMM)
    breakfast_end: str = Field("09:00", pattern=_HHMM)
    lunch_start: str = Field("11:30", pattern=_HHMM)
    lunch_end: str = Field("13:30", pattern=_HHMM)
    dinner_start: str = Field("17:30", pattern=_HHMM)
    dinner_end: str = Field("19:30", pattern=_HHMM)

    @model_validator(mode="after")
    def _ordered(self) -> DayPace:
        for a, b in (("day_start", "day_end"), ("breakfast_start", "breakfast_end"),
                     ("lunch_start", "lunch_end"), ("dinner_start", "dinner_end")):
            if minutes(getattr(self, a)) >= minutes(getattr(self, b)):
                raise ValueError(f"{a} must be before {b}")
        return self


def minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def ramp(t: int, start: int, end: int) -> float:
    """0 before `start`, 1 from `end`, linear in between."""
    if t <= start:
        return 0.0
    if t >= end:
        return 1.0
    return (t - start) / (end - start)


def day_fraction(now: time, pace: DayPace) -> float:
    return ramp(now.hour * 60 + now.minute, minutes(pace.day_start), minutes(pace.day_end))


def expected_kcal(now: time, pace: DayPace, meal_budgets: dict[str, int]) -> int:
    t = now.hour * 60 + now.minute
    total = 0.0
    for meal in ("breakfast", "lunch", "dinner"):
        start = minutes(getattr(pace, f"{meal}_start"))
        end = minutes(getattr(pace, f"{meal}_end"))
        total += meal_budgets.get(meal, 0) * ramp(t, start, end)
    total += meal_budgets.get("snack", 0) * ramp(t, minutes(pace.day_start), minutes(pace.day_end))
    return round(total)


def snack_budget(now: time, pace: DayPace, meal_budgets: dict[str, int],
                 eaten_by_slot: dict[str, float]) -> int:
    """Snacks are the day's buffer: what a meal went over comes off the snack budget
    at once; what a meal stayed under is added only once that meal's window has
    ended (lunch's budget isn't snack money at 10:00). Never below 0."""
    t = now.hour * 60 + now.minute
    total = float(meal_budgets.get("snack", 0))
    for meal in ("breakfast", "lunch", "dinner"):
        left = meal_budgets.get(meal, 0) - eaten_by_slot.get(meal, 0.0)
        if left < 0 or t >= minutes(getattr(pace, f"{meal}_end")):
            total += left
    return max(0, round(total))


def snack_allowed_now(now: time, pace: DayPace, budget: int) -> int:
    """The (buffer-adjusted) snack budget spread over the waking day."""
    return round(budget * day_fraction(now, pace))
