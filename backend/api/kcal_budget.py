"""Weekly kcal budget ("calorie banking"), pure functions, no I/O.

The week (Monday–Sunday) is one budget: the sum of each day's normal target.
What the earlier days of the week overspent is spread over the days that are
left, so an over-indulgent Tuesday is caught up by slightly smaller targets for
the rest of the week. A good day is never paid out: a light Monday doesn't raise
later targets, because the normal target already holds the planned deficit.

- Only days BEFORE the day in question count, so a day's adjusted target stays
  fixed while you eat (the ring counts that day's food against it).
- Unlogged past days count as eaten-at-target: a forgotten day neither creates
  nor hides a gap (the journey forecast makes the same assumption).
- Never below the sex's safe floor, never above the normal target. What can't be
  absorbed within the week (or what was saved) is reported, not carried over:
  every Monday starts clean.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

CAP_RATIO = 1.0  # saved kcal are never paid out: a day's target is at most its normal one


@dataclass(frozen=True)
class BudgetDay:
    day: date
    target: int | None       # normal target (None before the first weigh-in)
    eaten: float | None      # None = nothing logged
    adjusted: int | None     # that day's catch-up target


@dataclass(frozen=True)
class WeekBudget:
    week_start: date
    week_end: date
    days: list[BudgetDay]
    budget: int              # sum of the week's normal targets
    eaten_so_far: int        # logged kcal up to and including `as_of`
    balance_before: int      # kcal saved (+) / overspent (-) before `as_of`
    remaining_days: int      # `as_of` .. Sunday
    base: int | None         # `as_of`'s normal target
    adjusted: int | None     # `as_of`'s catch-up target
    floor_limited: bool
    cap_limited: bool
    unabsorbed: int          # kcal the week can't absorb within the floor / cap


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _adjusted(base: int, balance: float, remaining: int, floor: int) -> tuple[int, bool, bool, int]:
    want = base + balance / remaining
    cap = base * CAP_RATIO
    low = min(floor, base)  # a fixed target already below the floor isn't raised
    adj = max(low, min(cap, want))
    unabsorbed = round((want - adj) * remaining)
    return round(adj), want < low, want > cap, unabsorbed


def week_budget(
    as_of: date, targets: dict[date, int | None], eaten: dict[date, float], floor: int,
) -> WeekBudget:
    """The Monday–Sunday week containing `as_of`. `targets` holds each day's normal
    target (missing/None = no target that day); `eaten` the logged kcal per day."""
    start = monday_of(as_of)
    week = [start + timedelta(days=i) for i in range(7)]
    days: list[BudgetDay] = []
    balance = 0.0
    result = None
    for d in week:
        t = targets.get(d)
        e = eaten.get(d)
        adj = None
        if t is not None and d <= as_of:
            remaining = (week[-1] - d).days + 1
            adj, low, high, left = _adjusted(t, balance, remaining, floor)
            if d == as_of:
                result = (balance, remaining, t, adj, low, high, left)
            else:
                balance += t - (e if e is not None else t)
        days.append(BudgetDay(d, t, e, adj))

    # Days after `as_of` show the plan: the same per-day offset as `as_of`, i.e.
    # the overspend/saving spread evenly (within the floor and the cap).
    if result is not None:
        offset = result[3] - result[2]
        days = [
            BudgetDay(x.day, x.target, x.eaten, round(max(min(floor, x.target),
                                                          min(x.target * CAP_RATIO, x.target + offset))))
            if x.day > as_of and x.target is not None else x
            for x in days
        ]

    budget = sum(t for t in (targets.get(d) for d in week) if t is not None)
    eaten_so_far = round(sum(e for d, e in eaten.items() if start <= d <= as_of))
    if result is None:
        return WeekBudget(start, week[-1], days, budget, eaten_so_far, round(balance), 0,
                          None, None, False, False, 0)
    bal, remaining, base, adj, low, high, left = result
    return WeekBudget(start, week[-1], days, budget, eaten_so_far, round(bal), remaining,
                      base, adj, low, high, left)
