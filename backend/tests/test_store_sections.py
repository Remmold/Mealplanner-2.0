import asyncio
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from api.agent_core.recipe_tools import NewProduct
from api.ingredients import FOOD_GROUP_MAP, VALID_CATEGORIES
from api.recipe_lines import check_line
from api.shopping import update_store_layout
from api.store_sections import (
    CATEGORY_SECTION,
    SECTION_IDS,
    SLV_GROUP_SECTION,
    USDA_GROUP_SECTION,
    layout_error,
    section_for_category,
    section_for_product,
    section_for_usda_group,
    section_label,
    section_sort_index,
)

SLV_SEED = Path(__file__).resolve().parents[1] / "seeds" / "slv_foods.json"


def _slv_foods() -> list[dict]:
    return json.loads(SLV_SEED.read_text(encoding="utf-8"))


def test_every_livsmedelsverket_group_has_a_section():
    groups = {f["group"].strip() for f in _slv_foods()}
    assert sorted(groups - SLV_GROUP_SECTION.keys()) == []


def test_every_mapping_points_at_a_known_section():
    for mapping in (SLV_GROUP_SECTION, CATEGORY_SECTION, USDA_GROUP_SECTION):
        assert set(mapping.values()) <= set(SECTION_IDS)


def test_every_legacy_category_and_mapped_usda_group_has_a_section():
    assert VALID_CATEGORIES <= CATEGORY_SECTION.keys()
    assert FOOD_GROUP_MAP.keys() <= USDA_GROUP_SECTION.keys()


def test_saved_section_wins_over_the_food_group():
    assert section_for_product("sauces", "Ost", "Béarnaisesås") == "sauces"


def test_unknown_saved_section_falls_back_to_the_food_group():
    assert section_for_product("bogus", "Rött kött", "Lövbiff") == "meat"


def test_no_section_and_no_group_is_other():
    assert section_for_product(None, None, "Tacosås") == "other"
    assert section_for_product(None, "Inte en grupp", "x") == "other"


def test_fresh_herbs_and_garlic_go_to_produce_dried_spices_stay():
    assert section_for_product(None, "Krydda", "Dill, färsk") == "produce"
    assert section_for_product(None, "Krydda", "Vitlök") == "produce"
    assert section_for_product(None, "Krydda", "Persilja") == "produce"
    assert section_for_product(None, "Krydda", "Tacokrydda") == "spices"


def test_frozen_veg_and_berries_go_to_frozen_tins_stay():
    assert section_for_product(None, "Grönsaksprodukter", "Sommargrönsaker, frysta") == "frozen"
    assert section_for_product(None, "Processad frukt och bär", "Hallon med socker, frysta") == "frozen"
    assert section_for_product(None, "Grönsaksprodukter", "Krossade/hela tomater, konserverade") == "tins"


def test_legacy_lines_map_through_category_or_usda_group():
    assert section_for_category("Dairy & Eggs") == "dairy"
    assert section_for_category(None) == "other"
    assert section_for_usda_group("Sausages and Luncheon Meats") == "deli"
    assert section_for_usda_group("Baby Foods") == "other"


def test_labels_in_both_languages():
    assert section_label("produce") == "Frukt & grönt"
    assert section_label("produce", sv=False) == "Fruit & veg"
    assert section_label("unknown") == "unknown"


def test_the_agent_must_pick_a_section_from_the_fixed_list():
    schema = NewProduct.model_json_schema()
    assert "section" in schema["required"]
    assert schema["properties"]["section"]["enum"] == list(SECTION_IDS)


def test_a_new_products_picked_section_rides_on_the_line():
    raw = {"label": "1 burk tacosås", "amount": 1, "unit": "forp",
           "product": {"name": "Tacosås", "package_g": 230, "kcal_per_100g": 40, "section": "sauces"}}
    assert check_line(raw, {}).section == "sauces"
    raw["product"]["section"] = "bogus"
    assert check_line(raw, {}).section is None


def test_a_saved_layout_beats_the_default_walking_order():
    layout = {"drinks": 0, "produce": 1}
    ordered = sorted(["produce", "meat", "drinks", "bread"], key=lambda s: section_sort_index(s, layout))
    assert ordered[:2] == ["drinks", "produce"]


def test_without_a_layout_sections_follow_the_walking_order():
    assert sorted(reversed(SECTION_IDS), key=lambda s: section_sort_index(s, {})) == list(SECTION_IDS)


def test_a_layout_must_name_known_sections_once_each():
    assert layout_error(list(SECTION_IDS)) is None
    assert layout_error([]) is not None
    assert "Fruits" in (layout_error(["produce", "Fruits"]) or "")
    assert layout_error(["produce", "produce"]) is not None


def test_saving_an_unknown_section_is_rejected_before_the_database():
    with pytest.raises(HTTPException) as e:
        asyncio.run(update_store_layout(["produce", "bogus"], user=None, household_id="x"))
    assert e.value.status_code == 400


def test_a_section_missing_from_a_saved_layout_follows_its_default_neighbour():
    layout = {s: i for i, s in enumerate(reversed([x for x in SECTION_IDS if x != "texmex"]))}
    ordered = sorted(SECTION_IDS, key=lambda s: section_sort_index(s, layout))
    assert ordered.index("texmex") == ordered.index("produce") + 1


def test_tex_mex_comes_right_after_fruit_and_veg():
    assert SECTION_IDS[:2] == ("produce", "texmex")
