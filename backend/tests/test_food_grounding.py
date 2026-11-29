from api.food_parse import ParsedItem, ground_items


def _item(fdc_id, est_kcal, name="x"):
    return ParsedItem(name=name, grams=100, fdc_id=fdc_id, est_kcal_per_100g=est_kcal,
                      est_protein_per_100g=1, est_carbs_per_100g=2, est_fat_per_100g=3)


DB = {
    1: {"kcal": 155.0, "protein": 13.0, "carbs": 1.1, "fat": 11.0},
    2: {"kcal": 717.0, "protein": 0.9, "carbs": 0.1, "fat": 81.0},
    3: {"kcal": 2.0, "protein": 0.1, "carbs": 0.0, "fat": 0.0},
    4: {"kcal": None, "protein": None, "carbs": None, "fat": None},
}


def test_db_value_used_when_it_agrees_with_estimate():
    [d] = ground_items([_item(1, 150)], DB)
    assert not d.estimated and d.fdc_id == 1
    assert d.per100.kcal == 155.0 and d.per100.fat_g == 11.0


def test_wrong_match_falls_back_to_estimate():
    [d] = ground_items([_item(2, 250)], DB)
    assert d.estimated and d.fdc_id is None
    assert d.per100.kcal == 250


def test_near_zero_foods_accept_db_value():
    [d] = ground_items([_item(3, 1)], DB)
    assert not d.estimated and d.per100.kcal == 2.0


def test_missing_or_unknown_fdc_uses_estimate():
    a, b, c = ground_items([_item(None, 300), _item(999, 300), _item(4, 300)], DB)
    assert a.estimated and b.estimated and c.estimated


def test_entry_totals_are_items_times_grams():
    from api.food_parse import DraftItem, Per100
    from api.tracking import _totals_for

    items = [
        DraftItem(name="egg", grams=120, fdc_id=1, estimated=False,
                  per100=Per100(kcal=155, protein_g=13, carbs_g=1.1, fat_g=11)),
        DraftItem(name="butter", grams=10, fdc_id=None, estimated=True,
                  per100=Per100(kcal=717, protein_g=0.9, carbs_g=0.1, fat_g=81)),
    ]
    t = _totals_for(items)
    assert t.kcal == round(186 + 71.7, 1)
    assert t.fat_g == round(13.2 + 8.1, 1)
