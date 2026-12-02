from api.food_parse import ParsedItem, ground_items
from api.servings import Food, Per100, serving


def _item(food_id, est_kcal, name="x", unit="g", gpu=1.0, amount=100.0):
    return ParsedItem(name=name, amount=amount, unit=unit, grams_per_unit=gpu, food_id=food_id,
                      est_kcal_per_100g=est_kcal, est_protein_per_100g=1,
                      est_carbs_per_100g=2, est_fat_per_100g=3)


def _food(key, kcal, *units):
    return Food(key=key, name=key, per100=Per100(kcal=kcal, protein_g=13, carbs_g=1.1, fat_g=11),
                servings=[serving(u, g) for u, g in units] + [serving("g", 1)])


CATALOGUE = {
    1: _food("slv:egg", 155.0, ("st", 60)),
    2: _food("slv:butter", 717.0, ("msk", 14)),
    3: _food("slv:coffee", 2.0, ("glas", 200)),
}


def test_catalogue_value_used_when_it_agrees_with_estimate():
    [d] = ground_items([_item(1, 150)], CATALOGUE)
    assert not d.food.estimated and d.food.key == "slv:egg"
    assert d.food.per100.kcal == 155.0


def test_wrong_match_falls_back_to_estimate():
    [d] = ground_items([_item(2, 250, name="Jordnötssmör")], CATALOGUE)
    assert d.food.estimated and d.food.key == "est:jordnötssmör"
    assert d.food.per100.kcal == 250


def test_near_zero_foods_accept_catalogue_value():
    [d] = ground_items([_item(3, 1)], CATALOGUE)
    assert not d.food.estimated and d.food.per100.kcal == 2.0


def test_missing_or_unknown_food_uses_estimate():
    a, b = ground_items([_item(None, 300), _item(999, 300)], CATALOGUE)
    assert a.food.estimated and b.food.estimated


def test_unit_the_food_has_is_kept_with_catalogue_grams():
    [d] = ground_items([_item(1, 150, unit="st", gpu=50, amount=2)], CATALOGUE)
    assert (d.amount, d.unit) == (2, "st")
    assert next(s.grams for s in d.food.servings if s.unit == "st") == 60


def test_plausible_new_unit_is_added_to_the_food():
    [d] = ground_items([_item(1, 150, unit="st_stor", gpu=68, amount=1)], CATALOGUE)
    assert d.unit == "st_stor"
    assert [s.unit for s in d.food.servings] == ["st", "st_stor", "g"]


def test_implausible_unit_falls_back_to_grams():
    [d] = ground_items([_item(2, 700, unit="tsk", gpu=80, amount=2)], CATALOGUE)
    assert (d.amount, d.unit) == (160, "g")


def test_estimated_food_keeps_its_unit_and_grams():
    [d] = ground_items([_item(None, 220, name="Lasagne", unit="portion", gpu=350, amount=1)], {})
    assert d.food.estimated and (d.amount, d.unit) == (1, "portion")
    assert d.food.default_unit == "portion"
    assert {s.unit: s.grams for s in d.food.servings} == {"portion": 350, "g": 1}


def test_estimated_liquid_gets_ml_dl_and_glas():
    [d] = ground_items([_item(None, 45, name="Juice", unit="glas", gpu=200, amount=1)], {})
    assert {s.unit for s in d.food.servings} >= {"glas", "dl", "ml", "g"}
