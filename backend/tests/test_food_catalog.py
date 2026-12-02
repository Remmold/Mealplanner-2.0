from api.food_catalog import FoodHit, merge_hits, normalize_off, tokens, valid_barcode
from api.servings import Food, Per100, serving


def _food(key):
    return Food(key=key, name=key, per100=Per100(kcal=100), servings=[serving("g", 1)])


def test_tokens_split_lowercase_and_escape_like_wildcards():
    assert tokens("  Kokt  ÄGG ") == ["kokt", "ägg"]
    assert tokens("100%_juice") == ["100\\%\\_juice"]
    assert tokens("") == []


def test_barcodes_are_8_to_14_digits():
    assert valid_barcode("7310865004703") and valid_barcode("12345678")
    assert not valid_barcode("1234567") and not valid_barcode("73108650047x3")


def test_history_comes_first_and_catalogue_duplicates_drop():
    hist = [FoodHit(food=_food("slv:2"), amount=2, unit="g", recent=True)]
    merged = merge_hits(hist, [_food("slv:1"), _food("slv:2")], favorite_keys={"slv:1"})
    assert [h.food.key for h in merged] == ["slv:2", "slv:1"]
    assert merged[0].recent and merged[1].favorite


def test_foods_sharing_an_everyday_name_show_once():
    a, b = _food("slv:1"), _food("slv:2")
    b = b.model_copy(update={"name": "SLV:1"})
    merged = merge_hits([], [a, b, _food("slv:3")], favorite_keys=set())
    assert [h.food.key for h in merged] == ["slv:1", "slv:3"]


def test_off_product_with_serving_defaults_to_portion():
    row = normalize_off("7310865004703", {
        "product_name_sv": "Mellanmjölk", "brands": "Arla, Arla Foods",
        "quantity": "1 l", "product_quantity": "1000", "product_quantity_unit": "ml",
        "serving_quantity": "250",
        "nutriments": {"energy-kcal_100g": 46, "proteins_100g": 3.5,
                       "carbohydrates_100g": 4.8, "fat_100g": 1.5},
    })
    assert row["name_sv"] == "Mellanmjölk" and row["brand"] == "Arla" and row["liquid"]
    units = {s["unit"]: s["grams"] for s in row["servings"]}
    assert units["portion"] == 250 and units["forp"] == 1000 and units["glas"] == 200
    assert row["default_unit"] == "portion"


def test_off_energy_in_kj_is_converted():
    row = normalize_off("12345678", {"product_name": "Bar", "product_quantity": "45",
                                     "nutriments": {"energy_100g": 2092}})
    assert row["kcal"] == 500.0 and row["default_unit"] == "forp"


def test_off_product_without_name_or_energy_is_rejected():
    assert normalize_off("12345678", {"product_name": "X", "nutriments": {}}) is None
    assert normalize_off("12345678", {"nutriments": {"energy-kcal_100g": 100}}) is None
