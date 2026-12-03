from api.servings import Food, Per100, as_whole_units, edited_food, serving

BREAD = Food(key="est:pågen limpa (5 skivor)", name="Pågen limpa (5 skivor)",
             per100=Per100(kcal=270), servings=[serving("g", 1)], estimated=True)


def test_add_slice_unit_and_rename():
    f = edited_food(BREAD, name="Pågen limpa", unit="skiva", grams=35)
    assert f.name == "Pågen limpa" and f.key == BREAD.key and f.default_unit == "skiva" and f.user_edited
    by = {s.unit: s.grams for s in f.servings}
    assert by["skiva"] == 35 and by["st"] == 35 and by["g"] == 1


def test_reweighing_a_slice_moves_st_along():
    f = edited_food(edited_food(BREAD, unit="skiva", grams=35), unit="skiva", grams=40)
    by = {s.unit: s.grams for s in f.servings}
    assert by["skiva"] == 40 and by["st"] == 40


def test_implausible_or_gram_units_refused():
    for unit, grams in (("skiva", 500), ("g", 1), ("nope", 10)):
        try:
            edited_food(BREAD, unit=unit, grams=grams)
        except (ValueError, KeyError):
            continue
        raise AssertionError(f"{unit} {grams} accepted")


def test_whole_units():
    assert as_whole_units(175, 35) == 5 and as_whole_units(70, 35) == 2
    assert as_whole_units(52.5, 35) == 1.5 and as_whole_units(60, 35) is None
