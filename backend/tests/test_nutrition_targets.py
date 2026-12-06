from api.nutrition_targets import bmr_mifflin, compute_targets, planning_weight, weeks_to_goal


def test_planning_weight_ignores_a_single_dip():
    w = planning_weight([170, 169.5, 165, 169.8, 169.3])
    assert abs(w - (165 + 169.8 + 169.3) / 3) < 1e-9
    assert w > 168


def test_planning_weight_is_biased_low_not_latest():
    w = planning_weight([172, 171, 170, 171.5])
    assert abs(w - (171 + 170 + 171.5) / 3) < 1e-9


def test_planning_weight_few_weighins_is_plain_mean():
    assert planning_weight([]) is None
    assert planning_weight([170]) == 170
    assert planning_weight([170, 169.3]) == 169.65


def test_bmr_mifflin_male_and_female():
    assert bmr_mifflin("male", 90, 180, 35) == 1855
    assert bmr_mifflin("female", 55, 160, 40) == 1189


def test_target_subtracts_weekly_deficit():
    t = compute_targets(sex="male", weight_kg=90, height_cm=180, age=35,
                        activity="light", weekly_loss_kg=0.5)
    assert t.bmr == 1855
    assert t.tdee == 2551
    assert t.kcal == 2001
    assert not t.floored


def test_macros_add_up_to_target():
    t = compute_targets(sex="male", weight_kg=90, height_cm=180, age=35,
                        activity="light", weekly_loss_kg=0.5)
    assert t.protein_g == 144
    assert abs(t.protein_g * 4 + t.carbs_g * 4 + t.fat_g * 9 - t.kcal) <= 10


def test_aggressive_goal_is_floored():
    t = compute_targets(sex="female", weight_kg=55, height_cm=160, age=40,
                        activity="sedentary", weekly_loss_kg=1.0)
    assert t.kcal == 1200
    assert t.floored


def test_override_wins_and_is_not_floored():
    t = compute_targets(sex="male", weight_kg=90, height_cm=180, age=35,
                        activity="light", weekly_loss_kg=0.5, kcal_override=1800)
    assert t.kcal == 1800
    assert not t.floored


def test_protein_uses_goal_weight_when_it_is_lower():
    t = compute_targets(sex="male", weight_kg=170, height_cm=189, age=35,
                        activity="sedentary", weekly_loss_kg=0.5, goal_weight_kg=90)
    assert (t.kcal, t.protein_g, t.fat_g) == (2704, 144, 90)
    assert t.carbs_g == 329
    no_goal = compute_targets(sex="male", weight_kg=170, height_cm=189, age=35,
                              activity="sedentary", weekly_loss_kg=0.5)
    assert no_goal.kcal == t.kcal and no_goal.protein_g == 272


def test_goal_above_current_weight_keeps_current_weight_protein():
    t = compute_targets(sex="female", weight_kg=55, height_cm=165, age=30,
                        activity="light", weekly_loss_kg=0, goal_weight_kg=60)
    assert t.protein_g == 88


def _profile(**kw):
    from api.tracking import BodyProfileIn

    base = dict(sex="male", birth_year=1991, height_cm=189, activity="sedentary",
                goal_weight_kg=90, weekly_loss_kg=0.5)
    return BodyProfileIn(**{**base, **kw})


def test_every_metric_moves_the_target():
    from datetime import date

    from api.tracking import _with_targets

    day = date(2026, 12, 2)
    base = _with_targets(_profile(), 170, day).targets.kcal
    changed = {
        "weight": _with_targets(_profile(), 165, day),
        "height": _with_targets(_profile(height_cm=180), 170, day),
        "age (birth year)": _with_targets(_profile(birth_year=1981), 170, day),
        "age (a later day)": _with_targets(_profile(), 170, date(2036, 12, 2)),
        "sex": _with_targets(_profile(sex="female"), 170, day),
        "activity": _with_targets(_profile(activity="moderate"), 170, day),
        "pace": _with_targets(_profile(weekly_loss_kg=1), 170, day),
        "fixed target": _with_targets(_profile(kcal_target_override=2200), 170, day),
    }
    for what, out in changed.items():
        assert out.targets.kcal != base, f"changing {what} left the target at {base}"
    assert sum(_with_targets(_profile(), 170, day).meal_targets.values()) == base


def test_no_target_until_the_profile_is_complete():
    from datetime import date

    from api.tracking import _with_targets

    assert _with_targets(_profile(height_cm=None), 170, date(2026, 12, 2)).targets is None
    assert _with_targets(_profile(), None, date(2026, 12, 2)).targets is None


def test_weeks_to_goal():
    assert weeks_to_goal(90, 80, 0.5) == 20
    assert weeks_to_goal(80, 80, 0.5) is None
    assert weeks_to_goal(90, None, 0.5) is None
    assert weeks_to_goal(90, 80, 0) is None
