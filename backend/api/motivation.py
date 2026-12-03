"""Motivation on the journey (pure functions, no I/O): stamps, streaks, records
and the weekly postcard.

- Stamps are earned once and keep their date. Weight stamps (first kg, every
  5 kg lost, 5/10/15/20/25 % of the start weight, halfway, goal) use the trend,
  not single weigh-ins, so a salty-day dip doesn't earn one and a bounce doesn't
  take it back. Habit stamps come from streaks reaching a length.
- Streaks: days in a row with food logged (still alive today until the day is
  over), weeks in a row with a weigh-in, completed weeks in a row within the
  kcal budget.
- Records: lowest weigh-in, best week on the trend, longest logging streak.
- Postcard: the last complete Monday–Sunday week in numbers, and how the goal
  date the trend points to moved since the week before.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from api.journey import WINDOW_DAYS, Point, slope_kg_per_day

PCT_STEPS = (5, 10, 15, 20, 25)
KG_STEP = 5
LOG_STREAKS = (3, 7, 30, 100)
WEIGH_WEEKS = (4, 12)
BUDGET_WEEKS = (1, 4, 12)
ON_TARGET_SLACK = 100  # kcal over the day's target that still counts as on target


@dataclass(frozen=True)
class Stamp:
    id: str             # e.g. "kg_5", "pct_10", "log_7"; the frontend words it
    kind: str           # "weight" | "habit"
    value: float        # kg lost, %, days or weeks
    earned_on: date | None
    target_kg: float | None = None  # weight stamps: the trend weight that earns it


@dataclass(frozen=True)
class Streak:
    current: int
    best: int
    alive: bool = True  # False: the streak is waiting on today/this week to continue


@dataclass(frozen=True)
class WeekResult:
    week_start: date
    balance: int        # + = under budget over the whole week
    logged_days: int


@dataclass(frozen=True)
class Postcard:
    week_start: date
    week_end: date
    trend_change_kg: float | None
    lost_total_kg: float | None
    logged_days: int
    on_target_days: int
    best_day: date | None          # the logged day closest to its target
    balance: int | None
    goal_date: date | None
    goal_date_week_before: date | None
    stamps: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Motivation:
    stamps: list[Stamp]
    log_streak: Streak
    weigh_streak: Streak
    budget_streak: Streak
    lowest: Point | None
    best_week: tuple[date, float] | None   # (week_start, kg change), most negative
    progress: float | None                 # 0..1 from start to goal, on the trend
    postcard: Postcard | None


def _trend_at(trend: list[Point], d: date) -> float | None:
    before = [p for p in trend if p.day <= d]
    return before[-1].kg if before else None


def _first_at_or_below(trend: list[Point], kg: float) -> date | None:
    return next((p.day for p in trend if p.kg <= kg + 1e-9), None)


def weight_stamps(start: Point, goal_kg: float | None, trend: list[Point]) -> list[Stamp]:
    """First kg, every KG_STEP kg lost, % of start weight, halfway and the goal,
    up to the goal (all of them when there's no goal set)."""
    to_lose = start.kg - goal_kg if goal_kg is not None and goal_kg < start.kg else None
    limit = to_lose if to_lose is not None else max(start.kg * 0.25, KG_STEP * 6)
    out: list[Stamp] = []

    def add(id_: str, value: float, lost: float) -> None:
        if lost > limit + 1e-9 or (to_lose is not None and abs(lost - to_lose) < 0.05 and id_ != "goal"):
            return
        target = round(start.kg - lost, 2)
        out.append(Stamp(id_, "weight", value, _first_at_or_below(trend, target), target))

    add("kg_1", 1, 1.0)
    kg = KG_STEP
    while kg <= limit + 1e-9:
        add(f"kg_{kg}", kg, float(kg))
        kg += KG_STEP
    for pct in PCT_STEPS:
        add(f"pct_{pct}", pct, start.kg * pct / 100)
    if to_lose is not None:
        add("halfway", 50, to_lose / 2)
        add("goal", 100, to_lose)
    return sorted(out, key=lambda s: (start.kg - (s.target_kg or 0), s.id))


def log_streak(logged: set[date], today: date) -> tuple[Streak, dict[int, date]]:
    """Days in a row with something logged. Today not logged yet doesn't break
    it (the day isn't over): the streak then counts up to yesterday and isn't
    'alive' until today gets a log. Also returns when each LOG_STREAKS length
    was first reached."""
    best, run, prev = 0, 0, None
    reached: dict[int, date] = {}
    for d in sorted(x for x in logged if x <= today):
        run = run + 1 if prev is not None and (d - prev).days == 1 else 1
        prev = d
        best = max(best, run)
        for n in LOG_STREAKS:
            if run == n and n not in reached:
                reached[n] = d
    alive = today in logged
    end = today if alive else today - timedelta(days=1)
    current, d = 0, end
    while d in logged:
        current += 1
        d -= timedelta(days=1)
    return Streak(current, best, alive), reached


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def weigh_streak(weigh_days: list[date], today: date) -> tuple[Streak, dict[int, date]]:
    """Monday–Sunday weeks in a row with at least one weigh-in; this week counts
    once it has one, and doesn't break the streak before Sunday is over."""
    weeks = sorted({_monday(d) for d in weigh_days if d <= today})
    best, run, prev = 0, 0, None
    reached: dict[int, date] = {}
    for w in weeks:
        run = run + 1 if prev is not None and (w - prev).days == 7 else 1
        prev = w
        best = max(best, run)
        for n in WEIGH_WEEKS:
            if run == n and n not in reached:
                reached[n] = min(d for d in weigh_days if _monday(d) == w)
    this = _monday(today)
    have = set(weeks)
    alive = this in have
    w, current = (this if alive else this - timedelta(days=7)), 0
    while w in have:
        current += 1
        w -= timedelta(days=7)
    return Streak(current, best, alive), reached


def budget_streak(weeks: list[WeekResult]) -> tuple[Streak, dict[int, date]]:
    """Completed weeks in a row within the kcal budget (balance >= 0), counting
    only weeks with something logged."""
    best, run = 0, 0
    reached: dict[int, date] = {}
    for w in sorted(weeks, key=lambda w: w.week_start):
        ok = w.logged_days > 0 and w.balance >= 0
        run = run + 1 if ok else 0
        best = max(best, run)
        for n in BUDGET_WEEKS:
            if run == n and n not in reached:
                reached[n] = w.week_start + timedelta(days=6)
    return Streak(run, best), reached


def goal_date(trend: list[Point], goal_kg: float | None, as_of: date) -> date | None:
    """Where the last WINDOW_DAYS of the trend (up to `as_of`) point to."""
    if goal_kg is None:
        return None
    recent = [p for p in trend if as_of - timedelta(days=WINDOW_DAYS) <= p.day <= as_of]
    if len(recent) < 2:
        return None
    slope = slope_kg_per_day(recent)
    now = recent[-1]
    if now.kg <= goal_kg:
        return None
    if slope >= 0:
        return None
    return now.day + timedelta(days=round((now.kg - goal_kg) / -slope))


def best_week(trend: list[Point], start: date, today: date) -> tuple[date, float] | None:
    """The complete Monday–Sunday week with the biggest trend drop."""
    best: tuple[date, float] | None = None
    w = _monday(start)
    while w + timedelta(days=6) < today:
        a = _trend_at(trend, w - timedelta(days=1)) or _trend_at(trend, w)
        b = _trend_at(trend, w + timedelta(days=6))
        if a is not None and b is not None and (best is None or b - a < best[1]):
            best = (w, round(b - a, 2))
        w += timedelta(days=7)
    return best if best and best[1] < 0 else None


def postcard(
    today: date, start: Point, goal_kg: float | None, trend: list[Point],
    eaten: dict[date, float], targets: dict[date, int | None], week: WeekResult | None,
    stamps: list[Stamp],
) -> Postcard | None:
    ws = _monday(today) - timedelta(days=7)
    we = ws + timedelta(days=6)
    if we < start.day:
        return None
    a = _trend_at(trend, ws - timedelta(days=1)) or _trend_at(trend, ws)
    b = _trend_at(trend, we)
    days = [ws + timedelta(days=i) for i in range(7)]
    logged = [d for d in days if d in eaten]
    on_target = [d for d in logged if targets.get(d) and eaten[d] <= targets[d] + ON_TARGET_SLACK]  # type: ignore[operator]
    scored = [(abs(eaten[d] - targets[d]), d) for d in logged if targets.get(d)]  # type: ignore[operator]
    return Postcard(
        week_start=ws, week_end=we,
        trend_change_kg=round(b - a, 2) if a is not None and b is not None else None,
        lost_total_kg=round(start.kg - b, 2) if b is not None else None,
        logged_days=len(logged), on_target_days=len(on_target),
        best_day=min(scored)[1] if scored else None,
        balance=week.balance if week else None,
        goal_date=goal_date(trend, goal_kg, we),
        goal_date_week_before=goal_date(trend, goal_kg, we - timedelta(days=7)),
        stamps=[s.id for s in stamps if s.earned_on and ws <= s.earned_on <= we],
    )


def motivation(
    today: date, start: Point, goal_kg: float | None, weights: list[Point], trend: list[Point],
    eaten: dict[date, float], targets: dict[date, int | None], weeks: list[WeekResult],
) -> Motivation:
    """`eaten`/`targets` per day (logged days only in `eaten`); `weeks` are the
    completed Monday–Sunday weeks since the start, oldest first."""
    stamps = weight_stamps(start, goal_kg, trend)
    logs, log_reached = log_streak(set(eaten), today)
    weighs, weigh_reached = weigh_streak([p.day for p in weights], today)
    budgets, budget_reached = budget_streak(weeks)
    stamps += [Stamp(f"log_{n}", "habit", n, log_reached.get(n)) for n in LOG_STREAKS]
    stamps += [Stamp(f"weigh_{n}", "habit", n, weigh_reached.get(n)) for n in WEIGH_WEEKS]
    stamps += [Stamp(f"budget_{n}", "habit", n, budget_reached.get(n)) for n in BUDGET_WEEKS]

    now = trend[-1].kg if trend else start.kg
    progress = None
    if goal_kg is not None and goal_kg < start.kg:
        progress = max(0.0, min(1.0, (start.kg - now) / (start.kg - goal_kg)))
    last = _monday(today) - timedelta(days=7)
    week = next((w for w in weeks if w.week_start == last), None)
    return Motivation(
        stamps=stamps, log_streak=logs, weigh_streak=weighs, budget_streak=budgets,
        lowest=min(weights, key=lambda p: (p.kg, p.day)) if weights else None,
        best_week=best_week(trend, start.day, today),
        progress=progress,
        postcard=postcard(today, start, goal_kg, trend, eaten, targets, week, stamps),
    )
