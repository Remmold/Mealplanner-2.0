from datetime import time

import pytest
from pydantic import ValidationError

from api.day_pace import DayPace, day_fraction, expected_kcal, snack_allowed_now, snack_budget

BUDGETS = {"breakfast": 676, "lunch": 811, "dinner": 947, "snack": 270}  # 2704/day
P = DayPace()


def test_nothing_expected_before_the_day_starts():
    assert expected_kcal(time(6, 30), P, BUDGETS) == 0
    assert day_fraction(time(6, 30), P) == 0


def test_breakfast_phases_in_across_its_window():
    # 08:00 = half of breakfast (07-09) + 1/15 of the snack budget (07-22)
    assert expected_kcal(time(8, 0), P, BUDGETS) == round(676 / 2 + 270 / 15)


def test_mid_afternoon_expects_breakfast_and_lunch():
    assert expected_kcal(time(15, 0), P, BUDGETS) == round(676 + 811 + 270 * 8 / 15)
    assert day_fraction(time(15, 0), P) == pytest.approx(8 / 15)


def test_the_whole_target_by_the_end_of_the_day():
    assert expected_kcal(time(22, 0), P, BUDGETS) == sum(BUDGETS.values())
    assert expected_kcal(time(23, 59), P, BUDGETS) == sum(BUDGETS.values())


def test_custom_times_are_respected():
    late = DayPace(breakfast_start="09:00", breakfast_end="10:00")
    assert expected_kcal(time(9, 0), late, {"breakfast": 600}) == 0
    assert expected_kcal(time(10, 0), late, {"breakfast": 600}) == 600


def test_times_must_be_valid_and_in_order():
    with pytest.raises(ValidationError):
        DayPace(lunch_start="13:30", lunch_end="11:30")
    with pytest.raises(ValidationError):
        DayPace(day_end="24:00")


B = {"breakfast": 676, "lunch": 811, "dinner": 947, "snack": 270}


def test_snack_buffer_takes_meal_excess_at_once():
    # 10:00: breakfast went 200 over; lunch not eaten yet doesn't count as saved.
    assert snack_budget(time(10, 0), DayPace(), B, {"breakfast": 876}) == 70


def test_snack_buffer_gets_leftovers_only_after_the_meal_window():
    eaten = {"breakfast": 676, "lunch": 611}
    assert snack_budget(time(13, 0), DayPace(), B, eaten) == 270  # lunch still on
    assert snack_budget(time(13, 30), DayPace(), B, eaten) == 470  # lunch over: +200


def test_snack_buffer_never_negative_and_spread_over_the_day():
    assert snack_budget(time(20, 0), DayPace(), B, {"breakfast": 676, "lunch": 811, "dinner": 1500}) == 0
    assert snack_allowed_now(time(14, 30), DayPace(), 400) == 200
