"""Creating a recipe in chat from products (spec Seam 2): the proposed line set
is checked against the products it names, and the approval card lists every
line with its product, marking the ones the recipe will create."""

import asyncio
import re
from pathlib import Path

from api.agent_core import recipe_tools
from api.recipe_lines import Product, check_lines, portion_text, proposed_nutrition, recipe_card
from api.servings import Per100

CHIPS = Product(id=7, name="Nachochips Santa Maria", food_group=None,
                units={"forp": 185, "g": 1},
                per100=Per100(kcal=500, protein_g=6, carbs_g=60, fat_g=25))
PRODUCTS = {"off:7310": CHIPS}


def _line(**over) -> dict:
    return {"label": "1 påse nachochips", "amount": 1, "unit": "forp", "product": "off:7310", **over}


def test_a_unit_the_product_does_not_have_is_rejected():
    _, errors = check_lines([_line(unit="dl")], PRODUCTS)
    assert len(errors) == 1 and "dl" in errors[0] and "forp" in errors[0]
    lines, errors = check_lines([_line(unit="forp")], PRODUCTS)
    assert not errors and lines[0].food_id == 7


def test_grams_are_always_a_valid_unit():
    lines, errors = check_lines([_line(amount=200, unit="g")], {"off:7310": Product(
        id=7, name="Nachochips", food_group=None, units={"forp": 185})})
    assert not errors and (lines[0].amount, lines[0].unit) == (200, "g")


DIP = {"name": "Dipmix Santa Maria", "package_g": 22, "kcal_per_100g": 330,
       "protein_per_100g": 8, "carbs_per_100g": 60, "fat_per_100g": 4}


def test_an_earlier_estimate_is_not_a_product_and_must_be_written_as_a_new_one():
    _, errors = check_lines([_line(product="est:dipmix", unit="g")], PRODUCTS)
    assert len(errors) == 1 and "new product" in errors[0]
    lines, errors = check_lines([_line(label="1 påse dipmix", product=DIP)], PRODUCTS)
    assert not errors and lines[0].new_product is not None and lines[0].grams == 22


def test_nutrition_outside_the_trackers_bounds_is_rejected():
    _, errors = check_lines([_line(product={**DIP, "kcal_per_100g": 2000})], PRODUCTS)
    assert len(errors) == 1 and "kcal_per_100g" in errors[0]
    _, errors = check_lines([_line(product={**DIP, "fat_per_100g": 101})], PRODUCTS)
    assert len(errors) == 1 and "fat_per_100g" in errors[0]
    _, errors = check_lines([_line(product={**DIP, "kcal_per_100g": 950, "fat_per_100g": 100})], PRODUCTS)
    assert not errors


def test_a_new_product_without_a_pack_size_has_no_pack_unit():
    no_pack = {k: v for k, v in DIP.items() if k != "package_g"}
    _, errors = check_lines([_line(product=no_pack, unit="forp")], PRODUCTS)
    assert len(errors) == 1 and "forp" in errors[0]
    _, errors = check_lines([_line(product=no_pack, amount=22, unit="g")], PRODUCTS)
    assert not errors


def test_an_empty_line_list_is_rejected():
    _, errors = check_lines([], PRODUCTS)
    assert errors == ["a recipe needs at least one line"]
    _, errors = check_lines([_line()], PRODUCTS)
    assert errors == []


def test_the_card_lists_every_line_with_its_product_and_marks_new_products():
    lines, errors = check_lines([
        _line(),
        _line(label="riven ost", amount=200, unit="g", product="off:7310"),
        _line(label="1 påse dipmix", product=DIP),
    ], PRODUCTS)
    assert not errors
    card = recipe_card('Skapa receptet "Nachos" (4 portioner):', lines)
    assert card.splitlines() == [
        'Skapa receptet "Nachos" (4 portioner):',
        "- 1 påse nachochips — 1 förp · Nachochips Santa Maria",
        "- riven ost — 200 g · Nachochips Santa Maria",
        "- 1 påse dipmix — 1 förp · Dipmix Santa Maria (ny produkt)",
    ]


def test_the_card_ends_with_kcal_per_portion_counting_new_products_values():
    lines, errors = check_lines([
        _line(),  # 185 g of chips at 500 kcal
        _line(label="riven ost", amount=200, unit="g"),  # 200 g more
        _line(label="1 påse dipmix", product=DIP),  # 22 g of the new product at 330 kcal
    ], PRODUCTS)
    assert not errors
    card = recipe_card('Skapa receptet "Nachos" (4 portioner):', lines,
                       portion_text(proposed_nutrition(lines, 4), sv=True))
    # (385 g × 500 + 22 g × 330) / 100 / 4 = 499.4 kcal
    assert card.splitlines()[-1] == "Per portion: 499 kcal · 6 g protein · 61 g kolhydrater · 24 g fett"


def _adapters() -> tuple[set[str], set[str]]:
    from api.agent_tools import build_chat_toolset
    from api.agent_core.context import ToolContext
    from api.auth import CurrentUser
    from api.mcp_server import mcp_app

    user = CurrentUser(user_id="00000000-0000-0000-0000-000000000000", email=None,
                       raw_token="", claims={})
    ctx = ToolContext(user=user, household_id="00000000-0000-0000-0000-000000000000")
    return ({t.name for t in asyncio.run(mcp_app.list_tools())},
            {t.name for t in build_chat_toolset(ctx, proposer=None)})


def test_create_recipe_replaces_generate_recipe_in_both_adapters_with_an_executor():
    from api.pending_actions import _EXECUTORS

    for tools in _adapters():
        assert "propose_create_recipe" in tools
        assert "propose_generate_recipe" not in tools
    src = Path(recipe_tools.__file__).read_text(encoding="utf-8")
    kinds = set(re.findall(r'kind="([a-z_.]+)"', src))
    assert kinds and kinds <= set(_EXECUTORS), kinds - set(_EXECUTORS)
    assert "recipe.create" not in _EXECUTORS


def test_the_tool_tells_the_agent_how_to_pick_products():
    doc = " ".join((recipe_tools.propose_create_recipe.__doc__ or "").split())
    for rule in ("Swedish everyday words", "the product the user named",
                 "write a new product", "pack size", "instead of substituting",
                 "at home"):
        assert rule in doc, rule


def test_amounts_are_rounded_to_what_the_recipe_stores_and_below_a_hundredth_is_rejected():
    lines, errors = check_lines([_line(amount=1.256)], PRODUCTS)
    assert not errors and lines[0].amount == 1.26
    _, errors = check_lines([_line(amount=0.004)], PRODUCTS)
    assert len(errors) == 1 and "0.01" in errors[0]
    lines, errors = check_lines([_line(amount=0.01, unit="g")], PRODUCTS)
    assert not errors and lines[0].amount == 0.01


def test_a_line_label_over_200_characters_is_rejected():
    _, errors = check_lines([_line(label="x" * 201)], PRODUCTS)
    assert len(errors) == 1 and "200" in errors[0]
    _, errors = check_lines([_line(label="x" * 200)], PRODUCTS)
    assert not errors


def test_recipe_name_and_instructions_are_bounded():
    from api.recipe_lines import check_recipe

    assert check_recipe("Tacos", 4, "dinner", ["Stek färsen."]) == []
    assert any("200" in e for e in check_recipe("x" * 201, 4, "dinner"))
    assert check_recipe(None, 4, "dinner")
    assert check_recipe(42, 4, "dinner")
    assert check_recipe("Tacos", 4, "dinner", "Stek färsen.")
    assert check_recipe("Tacos", 4, "dinner", [3])
    assert check_recipe("Tacos", 4, "dinner", ["x" * 1001])
    assert check_recipe("Tacos", 4, "dinner", ["steg"] * 51)


def test_accepting_a_card_of_a_kind_no_longer_offered_fails_saying_to_ask_again():
    import pytest
    from api.auth import CurrentUser
    from api.pending_actions import OutOfDateCard, execute, out_of_date_text

    user = CurrentUser(user_id="00000000-0000-0000-0000-000000000000", email=None,
                       raw_token="", claims={})
    with pytest.raises(OutOfDateCard):
        asyncio.run(execute("recipe.create", user, {}, "sv"))
    assert "igen" in out_of_date_text("sv")
    assert "again" in out_of_date_text("en")
