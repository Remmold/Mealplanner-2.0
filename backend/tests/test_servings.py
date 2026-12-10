import re
from pathlib import Path

import pytest

from api.nutrition_targets import MEAL_SPLIT, meal_targets
from api.servings import (
    BOUNDS, UNITS, Food, Per100, grams_for, normalize_servings, serving, totals_for,
)

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"


def _food(*units):
    return Food(key="slv:1", name="Ägg", per100=Per100(kcal=150, protein_g=12, carbs_g=1, fat_g=10),
                servings=[serving(u, g) for u, g in units])


def test_every_unit_has_labels_and_bounds():
    assert set(UNITS) == set(BOUNDS)


def test_grams_and_totals_follow_amount_times_unit():
    egg = _food(("st", 60), ("g", 1))
    grams = grams_for(egg, 2, "st")
    assert grams == 120
    t = totals_for(egg, grams)
    assert (t.kcal, t.protein_g, t.carbs_g, t.fat_g) == (180, 14.4, 1.2, 12)


def test_unknown_unit_is_rejected():
    with pytest.raises(ValueError):
        grams_for(_food(("g", 1)), 1, "skiva")


def test_normalize_drops_implausible_and_always_ends_in_grams():
    s = normalize_servings([("tsk", 50), ("msk", 14), ("skiva", 0), ("msk", 99)])
    assert [(x.unit, x.grams) for x in s] == [("msk", 14), ("g", 1)]


def test_liquids_get_ml_dl_glas_from_density():
    s = {x.unit: x.grams for x in normalize_servings([("dl", 103)], liquid=True)}
    assert s == {"glas": 206, "dl": 103, "ml": 1.03, "g": 1}


def _units(food):
    return {s.unit: s.grams for s in food.servings}


def test_slices_and_pieces_are_also_countable_in_st():
    assert _units(_food(("skiva", 13), ("g", 1)))["st"] == 13
    assert _units(_food(("bit", 25), ("g", 1)))["st"] == 25
    crisp = _food(("skiva", 12), ("g", 1))
    assert grams_for(crisp, 2, "st") == grams_for(crisp, 2, "skiva") == 24


def test_single_serving_pack_is_one_st_but_a_litre_is_not():
    assert _units(_food(("forp", 45), ("g", 1)))["st"] == 45
    assert "st" not in _units(_food(("forp", 1000), ("g", 1)))


def test_existing_st_is_kept_and_portions_do_not_become_st():
    egg = _food(("st", 55), ("skiva", 10), ("g", 1))
    assert _units(egg)["st"] == 55 and [s.unit for s in egg.servings].count("st") == 1
    assert "st" not in _units(_food(("portion", 300), ("dl", 60), ("g", 1)))


def test_derived_st_survives_a_snapshot_round_trip():
    food = _food(("skiva", 40), ("g", 1))
    again = Food(**food.model_dump())
    assert [s.unit for s in again.servings] == ["st", "skiva", "g"]


def test_meal_budgets_add_up_to_the_daily_target():
    assert sum(MEAL_SPLIT.values()) == 100
    for split in (None, {"breakfast": 33, "lunch": 0, "dinner": 34, "snack": 33}):
        for kcal in (1200, 1501, 2001, 2777):
            m = meal_targets(kcal, split)
            assert sum(m.values()) == kcal
            assert set(m) == {"breakfast", "lunch", "dinner", "snack"}


def test_a_skipped_meal_gets_no_budget():
    no_lunch = {"breakfast": 30, "lunch": 0, "dinner": 50, "snack": 20}
    for kcal in (1499, 1501, 2003):
        m = meal_targets(kcal, no_lunch)
        assert m["lunch"] == 0
        assert m["dinner"] >= m["breakfast"] > m["snack"]


def test_meal_split_must_cover_the_whole_day():
    from pydantic import ValidationError

    from api.tracking import MealSplit

    assert MealSplit().model_dump() == MEAL_SPLIT
    MealSplit(breakfast=40, lunch=0, dinner=60, snack=0)
    with pytest.raises(ValidationError):
        MealSplit(breakfast=40, lunch=0, dinner=50, snack=0)


def _allowed_sources() -> set[str]:
    pattern = re.compile(r"food_log_source_check\s+check\s*\(source\s+in\s*\(([^)]*)\)",
                         re.IGNORECASE)
    latest: set[str] | None = None
    for path in sorted(MIGRATIONS.glob("*.sql")):
        for match in pattern.finditer(path.read_text(encoding="utf-8")):
            latest = set(re.findall(r"'([^']+)'", match.group(1)))
    assert latest is not None
    return latest


def test_every_entry_source_is_allowed_by_the_food_log_constraint():
    from api.tracking import EntryIn

    pattern = EntryIn.model_fields["source"].metadata[0].pattern
    api_sources = set(re.findall(r"[a-z]+", pattern))
    assert api_sources <= _allowed_sources()
