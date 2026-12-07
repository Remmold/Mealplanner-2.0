from datetime import date, timedelta

import pytest

from api.journey import (
    KCAL_PER_KG, Point, expected_line, measure_burn, milestones, plan_line, slope_kg_per_day,
    trend_line, weekly_checkin,
)
from api.nutrition_targets import compute_targets

D0 = date(2026, 1, 5)  # a Monday


def days(n):
    return D0 + timedelta(days=n)


def simulated(true_burn=3000.0, intake=2500.0, n=40, noise=0.0, start_kg=170.0):
    """Weigh-ins every day for someone who really burns `true_burn` and eats `intake`."""
    per_day = (true_burn - intake) / KCAL_PER_KG
    weights = [Point(days(i), start_kg - per_day * i + (noise if i % 2 else -noise)) for i in range(n)]
    intake_by_day = {days(i): intake for i in range(n)}
    return weights, intake_by_day


def test_plan_goes_down_by_the_pace_each_week_and_stops_at_the_goal():
    pts = plan_line(Point(D0, 170), 160, 0.5, days(7 * 100))
    assert pts[1] == Point(days(7), 169.5)
    assert pts[-1].kg == 160 and len(pts) == 21


def test_expected_weight_follows_the_energy_balance():
    pts = expected_line(Point(D0, 170), days(10), {days(i): 2230 for i in range(10)},
                        burn_at=lambda w: 3000, target_at=lambda w: 0)
    assert pts[-1].kg == pytest.approx(169.0, abs=0.01)  # 770 kcal/day deficit = 0.1 kg/day
    assert not any(p.assumed for p in pts)


def test_unlogged_days_assume_the_target_and_are_flagged():
    pts = expected_line(Point(D0, 170), days(3), {days(0): 3000},
                        burn_at=lambda w: 3000, target_at=lambda w: 2230)
    assert [p.assumed for p in pts] == [False, False, True, True]
    assert pts[-1].kg == pytest.approx(169.8, abs=0.01)


def test_a_lighter_body_burns_less_in_the_prediction():
    pts = expected_line(Point(D0, 170), days(200), {}, burn_at=lambda w: 20 * w, target_at=lambda w: 2500)
    first_week = pts[0].kg - pts[7].kg
    last_week = pts[-8].kg - pts[-1].kg
    assert last_week < first_week


def test_off_days_are_kept_apart_from_what_was_banked():
    from api.journey import energy_balance

    burn = lambda w: 3000  # noqa: E731
    intake = {days(0): 2000, days(1): 2000, days(2): 3500, days(4): 2500}
    expected = expected_line(Point(D0, 170), days(6), intake, burn, lambda w: 2500)
    b = energy_balance(expected, intake, burn, today=days(5))
    assert (b.banked, b.given_back, b.net) == (2500, 500, 2000)
    assert (b.logged_days, b.unlogged_days, b.off_days) == (4, 1, 1)  # day 3 unlogged, today excluded
    assert [(w.week_start, w.net) for w in b.weeks] == [(D0, 2000)]


def test_balance_splits_into_calendar_weeks_and_ignores_today():
    from api.journey import energy_balance

    intake = {days(i): 2500 for i in range(10)}
    expected = expected_line(Point(D0, 170), days(10), intake, lambda w: 3000, lambda w: 2500)
    b = energy_balance(expected, intake, lambda w: 3000, today=days(9))
    assert [(w.week_start, w.net) for w in b.weeks] == [(D0, 3500), (days(7), 1000)]
    assert b.net == 4500


def test_projection_eating_to_target_reaches_the_goal_at_the_pace():
    from api.journey import project_to_goal

    pts = project_to_goal(Point(D0, 170), 165, burn_at=lambda w: 3000, target_at=lambda w: 2450)
    assert pts[-1].kg == 165 and pts[-1].assumed
    assert (pts[-1].day - D0).days == 70  # 550 kcal/day = 0.5 kg/week -> 10 weeks for 5 kg
    assert project_to_goal(Point(D0, 170), 165, lambda w: 3000, lambda w: 3000, max_days=30)[-1].kg == 170


def test_trend_smooths_and_moves_faster_after_a_gap():
    t = trend_line([Point(days(0), 100), Point(days(1), 101), Point(days(8), 101)])
    assert t[1].kg == pytest.approx(100.1)
    assert t[2].kg == pytest.approx(100.1 + (1 - 0.9 ** 7) * 0.9, abs=0.01)


def test_slope_of_a_straight_line():
    assert slope_kg_per_day([Point(days(i), 100 - 0.1 * i) for i in range(10)]) == pytest.approx(-0.1)


def test_measured_burn_recovers_the_true_burn_despite_scale_noise():
    weights, intake = simulated(noise=0.8)
    m = measure_burn(weights, intake, days(40), journey_start=D0)
    assert m.ready and m.burn == pytest.approx(3000, abs=150)
    assert m.avg_intake == 2500


def test_no_measurement_without_enough_data_or_during_the_water_days():
    weights, intake = simulated(n=40)
    few = measure_burn(weights[:3], intake, days(40), journey_start=D0)
    assert not few.ready and few.burn is None
    early = measure_burn(weights[:8], intake, days(8), journey_start=D0)
    assert not early.ready  # still inside the first WATER_DAYS


def test_todays_unfinished_intake_is_not_used():
    weights, intake = simulated()
    intake[days(40)] = 300  # breakfast only, today
    assert measure_burn(weights, intake, days(40), D0).avg_intake == 2500


def test_milestones_every_5_kg_down_to_the_goal_with_plan_dates():
    ms = milestones(Point(D0, 170), 90, 0.5, trend=[], today=D0)
    assert [m.kg for m in ms][:3] == [165, 160, 155] and ms[-1].kg == 90 and len(ms) == 16
    assert ms[0].plan_date == days(70)


def test_milestone_reached_and_projected_from_the_trend():
    trend = [Point(days(i), 171 - 0.2 * i) for i in range(30)]  # 0.2 kg/day
    ms = milestones(Point(D0, 171), 150, 0.5, trend, today=days(29))
    assert ms[0].kg == 170 and ms[0].reached_on == days(5)
    nxt = ms[1]  # 165, at 0.2 kg/day from 165.2 on day 29
    assert nxt.reached_on is None and nxt.projected_date == days(30)


def test_checkin_suggests_a_calibration_when_the_data_disagrees_with_the_formula():
    weights, intake = simulated(true_burn=3000, n=40)
    trend = trend_line(weights)
    c = weekly_checkin(days(42), trend, weights, intake, D0, 0.5, formula_burn=3250, current_adjust=0)
    assert c.week_start == days(35) and c.week_end == days(41)
    assert c.measurement.ready and c.suggested_adjust == pytest.approx(-250, abs=150)
    assert c.logged_days == 5  # days 35..39 logged in the simulation


def test_checkin_stays_quiet_when_already_calibrated():
    weights, intake = simulated(true_burn=3000, n=40)
    m = measure_burn(weights, intake, days(42), D0)
    c = weekly_checkin(days(42), trend_line(weights), weights, intake, D0, 0.5,
                       formula_burn=3250, current_adjust=int(m.burn - 3250))
    assert c.suggested_adjust is None


def test_calibration_shifts_burn_and_target_by_the_same_kcal():
    base = dict(sex="male", weight_kg=170, height_cm=189, age=35, activity="sedentary",
                weekly_loss_kg=0.5, goal_weight_kg=90)
    a, b = compute_targets(**base), compute_targets(**base, tdee_adjust=-200)
    assert (a.tdee - b.tdee, a.kcal - b.kcal) == (200, 200)
    assert a.bmr == b.bmr
