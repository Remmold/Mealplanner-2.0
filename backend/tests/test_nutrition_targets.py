from api.nutrition_targets import bmr_mifflin, compute_targets, weeks_to_goal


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


def test_weeks_to_goal():
    assert weeks_to_goal(90, 80, 0.5) == 20
    assert weeks_to_goal(80, 80, 0.5) is None
    assert weeks_to_goal(90, None, 0.5) is None
    assert weeks_to_goal(90, 80, 0) is None
