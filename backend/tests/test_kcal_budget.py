from datetime import date, timedelta

from api.kcal_budget import week_budget

MON = date(2026, 12, 7)


def d(i):
    return MON + timedelta(days=i)


TARGETS = {d(i): 2700 for i in range(7)}


def test_overeating_is_spread_over_the_rest_of_the_week():
    w = week_budget(d(1), TARGETS, {d(0): 3300}, floor=1500)  # Monday +600
    assert w.balance_before == -600 and w.remaining_days == 6
    assert w.adjusted == 2600 and w.base == 2700
    assert w.budget == 7 * 2700


def test_todays_own_food_does_not_move_todays_target():
    a = week_budget(d(1), TARGETS, {d(0): 3300}, 1500)
    b = week_budget(d(1), TARGETS, {d(0): 3300, d(1): 5000}, 1500)
    assert a.adjusted == b.adjusted and b.eaten_so_far == 8300


def test_saved_kcal_are_never_paid_out_to_later_days():
    w = week_budget(d(6), TARGETS, {d(i): 1700 for i in range(6)}, 1500)  # 6000 saved, Sunday
    assert w.adjusted == 2700 and w.cap_limited
    assert w.unabsorbed == 6000
    assert all(x.adjusted == 2700 for x in week_budget(d(2), TARGETS, {d(0): 1000}, 1500).days if x.day >= d(1))


def test_a_good_day_offsets_a_later_overspend_but_never_lifts_the_target():
    w = week_budget(d(2), TARGETS, {d(0): 2200, d(1): 3200}, 1500)  # -500 saved, +500 over: net 0
    assert w.balance_before == 0 and w.adjusted == 2700


def test_never_below_the_floor_and_the_rest_is_reported():
    w = week_budget(d(6), TARGETS, {d(i): 3700 for i in range(6)}, 1500)  # 6000 over, Sunday
    assert w.adjusted == 1500 and w.floor_limited
    assert w.unabsorbed == -(6000 - 1200)


def test_unlogged_days_count_as_on_target():
    w = week_budget(d(3), TARGETS, {d(0): 2700}, 1500)
    assert w.balance_before == 0 and w.adjusted == 2700


def test_monday_starts_clean():
    w = week_budget(d(7), {**TARGETS, d(7): 2700}, {d(i): 4000 for i in range(7)}, 1500)
    assert w.week_start == d(7) and w.balance_before == 0 and w.adjusted == 2700


def test_each_past_day_shows_the_target_it_had_back_then_and_the_rest_the_plan():
    w = week_budget(d(3), TARGETS, {d(0): 3300, d(1): 2600, d(2): 2600}, 1500)
    assert [x.adjusted for x in w.days] == [2700, 2600, 2600, 2600, 2600, 2600, 2600]


def test_the_plan_spreads_the_catch_up_evenly_over_the_days_left():
    w = week_budget(d(2), TARGETS, {d(0): 3300, d(1): 3300}, 1500)  # 1200 over, 5 days left
    assert [x.adjusted for x in w.days[2:]] == [2460] * 5
    assert sum(x.adjusted for x in w.days[2:]) == 5 * 2700 - 1200


def test_days_before_the_first_weigh_in_have_no_target_and_dont_count():
    targets = {d(i): (None if i < 2 else 2700) for i in range(7)}
    w = week_budget(d(3), targets, {d(0): 5000, d(2): 3200}, 1500)
    assert w.days[0].target is None and w.budget == 5 * 2700
    assert w.balance_before == -500 and w.adjusted == 2700 - 125


def test_a_fixed_target_below_the_floor_is_not_raised():
    targets = {d(i): 1400 for i in range(7)}
    w = week_budget(d(1), targets, {d(0): 1400}, 1500)
    assert w.adjusted == 1400 and not w.floor_limited
