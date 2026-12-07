"""Weight-loss journey model (pure functions, no I/O).

Three weight lines and one measurement:

- plan:     start weight minus the chosen weekly pace, down to the goal.
- expected: what the scale "should" say if the logging is accurate — a daily
            energy balance from the start weigh-in: weight drops by
            (burn - intake) / 7700 per day, with burn recomputed from the
            predicted weight (a lighter body burns less). Days with nothing
            logged assume the day's target and are flagged.
- trend:    the weigh-ins smoothed (exponential moving average), because the
            scale swings ±1-2 kg a day with water, salt and food.
- measured burn: average logged intake + the trend's weight change × 7700,
            over the last three weeks of data. It measures TOTAL daily burn; the
            scale can't separate resting burn from activity. The first days of a
            deficit drop water and glycogen, not fat, so they're left out.

Accepting a weekly check-in stores (measured - formula) as a calibration that
api.nutrition_targets adds to the formula's burn, so targets keep following
the weight while matching the user's real data.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

KCAL_PER_KG = 7700.0
WATER_DAYS = 10          # first days of a deficit: water/glycogen, not fat
WINDOW_DAYS = 21         # measurement window
MIN_WEIGHINS = 4
MIN_SPAN_DAYS = 10
MIN_LOGGED_DAYS = 7
TREND_DAILY_KEEP = 0.9   # Hacker's Diet smoothing: 10 % of each day's gap
SUGGEST_MIN_DELTA = 50   # kcal; smaller calibration changes aren't worth asking about
MILESTONE_STEP_KG = 5.0


@dataclass(frozen=True)
class Point:
    day: date
    kg: float
    assumed: bool = False


@dataclass(frozen=True)
class Measurement:
    ready: bool
    burn: float | None
    avg_intake: float | None
    kg_per_week: float | None
    weighins: int
    logged_days: int
    span_days: int
    window_start: date
    window_end: date


@dataclass(frozen=True)
class Milestone:
    kg: float
    plan_date: date | None
    projected_date: date | None
    reached_on: date | None


@dataclass(frozen=True)
class Checkin:
    week_start: date
    week_end: date
    trend_change_kg: float | None
    plan_change_kg: float
    avg_intake: float | None
    logged_days: int
    measurement: Measurement
    suggested_adjust: int | None
    current_adjust: int


# ---------------------------------------------------------------------------


def plan_line(start: Point, goal_kg: float | None, pace_kg_week: float, until: date) -> list[Point]:
    """Weekly points from the start at the chosen pace, until the goal or `until`."""
    out = [Point(start.day, start.kg)]
    if pace_kg_week <= 0:
        return out + [Point(until, start.kg)] if until > start.day else out
    d, kg = start.day, start.kg
    floor = goal_kg if goal_kg is not None else float("-inf")
    while d < until and kg > floor:
        d += timedelta(days=7)
        kg = max(floor, kg - pace_kg_week)
        out.append(Point(d, round(kg, 2)))
    return out


def expected_line(
    start: Point,
    end: date,
    intake_by_day: dict[date, float],
    burn_at: Callable[[float], float],
    target_at: Callable[[float], float],
) -> list[Point]:
    """Daily energy balance from the start weigh-in to `end`. The point for day
    d+1 reflects what was eaten on day d; unlogged days assume the target."""
    out = [Point(start.day, start.kg)]
    w, d = start.kg, start.day
    while d < end:
        intake = intake_by_day.get(d)
        assumed = intake is None
        if assumed:
            intake = target_at(w)
        w -= (burn_at(w) - intake) / KCAL_PER_KG
        d += timedelta(days=1)
        out.append(Point(d, round(w, 2), assumed))
    return out


@dataclass(frozen=True)
class WeekBalance:
    week_start: date
    net: int
    logged_days: int


@dataclass(frozen=True)
class EnergyBalance:
    banked: int          # kcal under burn, summed over days that ended under burn
    given_back: int      # kcal over burn, summed over the off days
    net: int             # banked - given_back
    logged_days: int
    unlogged_days: int
    off_days: int
    weeks: list[WeekBalance]


def energy_balance(
    expected: list[Point], intake_by_day: dict[date, float],
    burn_at: Callable[[float], float], today: date,
) -> EnergyBalance:
    """Burn minus intake from the first weigh-in up to yesterday, on logged days only.
    Off days subtract from the total but never erase the days that went well, so
    `banked` and `given_back` are kept apart. `expected[i]` is the predicted
    weight at the start of its day, which is what that day's burn depends on."""
    banked = given_back = off_days = logged = unlogged = 0
    per_week: dict[date, list[int]] = {}
    for p in expected:
        if p.day >= today:
            break
        intake = intake_by_day.get(p.day)
        if intake is None:
            unlogged += 1
            continue
        diff = round(burn_at(p.kg) - intake)
        logged += 1
        if diff >= 0:
            banked += diff
        else:
            given_back -= diff
            off_days += 1
        per_week.setdefault(p.day - timedelta(days=p.day.weekday()), []).append(diff)
    weeks = [WeekBalance(w, sum(v), len(v)) for w, v in sorted(per_week.items())]
    return EnergyBalance(banked, given_back, banked - given_back, logged, unlogged, off_days, weeks)


def project_to_goal(
    start: Point,
    goal_kg: float | None,
    burn_at: Callable[[float], float],
    target_at: Callable[[float], float],
    max_days: int = 2000,
) -> list[Point]:
    """From today's expected weight forward, eating exactly the (changing) target
    every day: weekly points until the goal, or max_days if it's never reached."""
    out = [start]
    w, d = start.kg, start.day
    floor = goal_kg if goal_kg is not None else float("-inf")
    for i in range(1, max_days + 1):
        w -= (burn_at(w) - target_at(w)) / KCAL_PER_KG
        d += timedelta(days=1)
        if w <= floor:
            out.append(Point(d, round(floor, 2), True))
            break
        if i % 7 == 0:
            out.append(Point(d, round(w, 2), True))
    return out


def trend_line(weights: list[Point]) -> list[Point]:
    """Exponential moving average of the weigh-ins; a weigh-in after a gap of n
    days moves the trend by 1 - 0.9^n of the difference."""
    out: list[Point] = []
    for p in sorted(weights, key=lambda p: p.day):
        if not out:
            out.append(Point(p.day, p.kg))
            continue
        gap = (p.day - out[-1].day).days
        alpha = 1 - TREND_DAILY_KEEP ** max(gap, 1)
        out.append(Point(p.day, round(out[-1].kg + alpha * (p.kg - out[-1].kg), 2)))
    return out


def slope_kg_per_day(points: list[Point]) -> float:
    """Least-squares slope through the weigh-ins (robust to uneven spacing)."""
    xs = [p.day.toordinal() for p in points]
    ys = [p.kg for p in points]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def measure_burn(
    weights: list[Point], intake_by_day: dict[date, float], today: date, journey_start: date,
) -> Measurement:
    """Measured total daily burn over the last WINDOW_DAYS (skipping the first
    WATER_DAYS of the journey). Today is still in progress, so its intake isn't used."""
    window_end = today - timedelta(days=1)
    window_start = max(today - timedelta(days=WINDOW_DAYS), journey_start + timedelta(days=WATER_DAYS))
    ws = [p for p in weights if window_start <= p.day <= today]
    logged = [k for d, k in intake_by_day.items() if window_start <= d <= window_end]
    span = (ws[-1].day - ws[0].day).days if len(ws) >= 2 else 0
    ready = len(ws) >= MIN_WEIGHINS and span >= MIN_SPAN_DAYS and len(logged) >= MIN_LOGGED_DAYS
    if not ready:
        return Measurement(False, None, None, None, len(ws), len(logged), span, window_start, window_end)
    slope = slope_kg_per_day(ws)
    avg_intake = sum(logged) / len(logged)
    burn = avg_intake - slope * KCAL_PER_KG
    return Measurement(True, round(burn), round(avg_intake), round(slope * 7, 2),
                       len(ws), len(logged), span, window_start, window_end)


def milestones(
    start: Point, goal_kg: float | None, pace_kg_week: float, trend: list[Point], today: date,
) -> list[Milestone]:
    """Every MILESTONE_STEP_KG below the start, plus the goal: when the plan gets
    there, when the current trend would, and when the trend actually did."""
    if goal_kg is None or goal_kg >= start.kg:
        return []
    marks: list[float] = []
    m = (start.kg // MILESTONE_STEP_KG) * MILESTONE_STEP_KG
    if m >= start.kg:
        m -= MILESTONE_STEP_KG
    while m > goal_kg:
        marks.append(m)
        m -= MILESTONE_STEP_KG
    marks.append(goal_kg)

    recent = [p for p in trend if p.day >= today - timedelta(days=WINDOW_DAYS)]
    slope = slope_kg_per_day(recent) if len(recent) >= 2 else 0.0
    now = trend[-1] if trend else start
    out = []
    for kg in marks:
        plan = (start.day + timedelta(weeks=(start.kg - kg) / pace_kg_week)) if pace_kg_week > 0 else None
        reached = next((p.day for p in trend if p.kg <= kg), None)
        projected = None
        if reached is None and slope < 0:
            projected = now.day + timedelta(days=round((now.kg - kg) / -slope))
        out.append(Milestone(kg, plan, projected, reached))
    return out


def weekly_checkin(
    today: date,
    trend: list[Point],
    weights: list[Point],
    intake_by_day: dict[date, float],
    journey_start: date,
    pace_kg_week: float,
    formula_burn: float,
    current_adjust: int,
) -> Checkin | None:
    """The last complete Monday–Sunday week, with a calibration suggestion when
    the measured burn differs enough from the formula's. `formula_burn` is the
    uncalibrated formula (BMR × activity) at the current weight."""
    week_start = today - timedelta(days=today.weekday() + 7)
    week_end = week_start + timedelta(days=6)
    if week_end < journey_start:
        return None

    def trend_at(d: date) -> float | None:
        before = [p for p in trend if p.day <= d]
        return before[-1].kg if before else None

    t0 = trend_at(week_start - timedelta(days=1)) or trend_at(week_start)
    t1 = trend_at(week_end)
    logged = [k for d, k in intake_by_day.items() if week_start <= d <= week_end]
    m = measure_burn(weights, intake_by_day, week_end + timedelta(days=1), journey_start)
    suggested = None
    if m.ready and m.burn is not None:
        candidate = int(round((m.burn - formula_burn) / 10) * 10)
        candidate = max(-1500, min(1500, candidate))
        if abs(candidate - current_adjust) >= SUGGEST_MIN_DELTA:
            suggested = candidate
    return Checkin(
        week_start=week_start,
        week_end=week_end,
        trend_change_kg=round(t1 - t0, 2) if t0 is not None and t1 is not None else None,
        plan_change_kg=-pace_kg_week,
        avg_intake=round(sum(logged) / len(logged)) if logged else None,
        logged_days=len(logged),
        measurement=m,
        suggested_adjust=suggested,
        current_adjust=current_adjust,
    )
