from datetime import date, timedelta

from api.journey import Point, trend_line
from api.motivation import (
    WeekResult, budget_streak, goal_date, log_streak, motivation, weigh_streak, weight_stamps,
)

D0 = date(2026, 11, 2)  # a Monday


def days(n: int, first: date = D0) -> list[date]:
    return [first + timedelta(days=i) for i in range(n)]


def falling(start_kg: float, per_day: float, n: int) -> list[Point]:
    return [Point(d, round(start_kg - per_day * i, 2)) for i, d in enumerate(days(n))]


def test_weight_stamps_follow_the_trend_and_stop_at_the_goal():
    weights = falling(150, 0.2, 40)  # 150 → 142.2 on the scale
    trend = trend_line(weights)
    stamps = {s.id: s for s in weight_stamps(weights[0], 140, trend)}
    assert "goal" in stamps and "halfway" in stamps and "kg_10" not in stamps  # 10 kg = the goal itself
    assert stamps["kg_1"].earned_on is not None and stamps["kg_5"].earned_on is not None
    assert stamps["pct_5"].target_kg == 142.5 and stamps["goal"].earned_on is None
    # earned on the trend, which lags the scale: later than the day the scale first showed it
    scale_day = next(p.day for p in weights if p.kg <= 145)
    assert stamps["kg_5"].earned_on > scale_day


def test_log_streak_survives_an_unlogged_today_and_records_lengths():
    logged = set(days(7)) | set(days(3, D0 + timedelta(days=9)))
    s, reached = log_streak(logged, D0 + timedelta(days=11))
    assert (s.current, s.best, s.alive) == (3, 7, True) and reached[7] == D0 + timedelta(days=6)
    s, _ = log_streak(logged, D0 + timedelta(days=12))
    assert (s.current, s.alive) == (3, False)  # today not logged yet: still 3, waiting
    s, _ = log_streak(logged, D0 + timedelta(days=13))
    assert s.current == 0  # a whole day missed


def test_weigh_streak_counts_weeks():
    ds = [D0 + timedelta(weeks=i, days=2) for i in range(5)]
    s, reached = weigh_streak(ds, D0 + timedelta(weeks=5, days=1))  # this week: none yet
    assert (s.current, s.best, s.alive) == (5, 5, False) and 4 in reached


def test_budget_streak_needs_logging_and_resets():
    ws = [WeekResult(D0 + timedelta(weeks=i), b, 7) for i, b in enumerate([10, 200, -50, 5, 0])]
    s, reached = budget_streak(ws)
    assert (s.current, s.best) == (2, 2) and reached[1] == D0 + timedelta(days=6)
    s, _ = budget_streak([WeekResult(D0, 3000, 0)])
    assert s.current == 0


def test_goal_date_moves_with_the_trend():
    trend = trend_line(falling(150, 0.15, 30))
    d = goal_date(trend, 140, D0 + timedelta(days=29))
    assert d is not None and d > D0 + timedelta(days=29)
    assert goal_date(trend, None, D0 + timedelta(days=29)) is None


def test_motivation_postcard_for_last_week():
    weights = falling(150, 0.15, 16)
    trend = trend_line(weights)
    today = D0 + timedelta(days=15)  # Tuesday of week 3
    eaten = {d: 2500.0 for d in days(15)}
    eaten[D0 + timedelta(days=9)] = 2710.0
    targets = {d: 2600 for d in days(16)}
    weeks = [WeekResult(D0, 700, 7), WeekResult(D0 + timedelta(weeks=1), 590, 7)]
    m = motivation(today, weights[0], 140, weights, trend, eaten, targets, weeks)
    p = m.postcard
    assert p is not None and p.week_start == D0 + timedelta(weeks=1)
    assert (p.logged_days, p.on_target_days, p.balance) == (7, 6, 590)
    assert p.trend_change_kg is not None and p.trend_change_kg < 0
    assert m.log_streak.current == 15 and m.log_streak.alive is False
    assert m.budget_streak.current == 2 and 0 < (m.progress or 0) < 1
    assert m.lowest == weights[-1]
