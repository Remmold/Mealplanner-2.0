"""Editing a recipe's lines in chat (spec Seam 2): a list of operations on one
recipe is checked against its lines and the products it names, and the card
says each operation in plain words, then the recipe's new kcal per portion."""

import re
from pathlib import Path

from api.agent_core import recipe_tools
from api.recipe_lines import Line, Product, apply_edits
from api.servings import Per100

CHEDDAR = Product(id=14, name="Cheddar riven", food_group=None, units={"forp": 150},
                  per100=Per100(kcal=400, protein_g=25, carbs_g=1, fat_g=33))
TACOMIX = Product(id=15, name="Riven ost tacomix", food_group=None, units={"forp": 300},
                  per100=Per100(kcal=350, protein_g=24, carbs_g=2, fat_g=27))
BY_ID = {14: CHEDDAR, 15: TACOMIX}
BY_KEY = {"off:15": TACOMIX}

CHEESE = Line(id="l-cheese", label="riven ost", food_id=14, amount=1, unit="forp")
TOMATO = Line(id="l-tomato", fdc_id=169998, quantity_g=200.0)
RECIPE = [CHEESE, TOMATO]
NAMES = {169998: "Tomatoes"}

NEW_CHEESE = {"name": "Riven ost tacomix", "package_g": 300, "kcal_per_100g": 350,
              "protein_per_100g": 24, "carbs_per_100g": 2, "fat_per_100g": 27}


def _edit(*ops, lines=RECIPE, sv=True):
    return apply_edits(lines, list(ops), BY_ID, BY_KEY, NAMES, sv)


def test_swap_or_set_on_a_legacy_line_is_rejected_but_remove_is_accepted():
    for op in ({"op": "swap_product", "line_id": "l-tomato", "product": "off:15"},
               {"op": "set_amount", "line_id": "l-tomato", "amount": 300, "unit": "g"},
               {"op": "set_label", "line_id": "l-tomato", "label": "tomater"}):
        _, errors = _edit(op)
        assert len(errors) == 1 and "legacy" in errors[0], op
    _, errors = _edit({"op": "remove", "line_id": "l-tomato"})
    assert errors == []
    for op in ({"op": "swap_product", "line_id": "l-cheese", "product": "off:15"},
               {"op": "set_amount", "line_id": "l-cheese", "amount": 2},
               {"op": "set_label", "line_id": "l-cheese", "label": "ost"}):
        _, errors = _edit(op)
        assert errors == [], op


def test_a_line_id_that_is_not_in_the_recipe_is_rejected():
    _, errors = _edit({"op": "remove", "line_id": "l-other"})
    assert len(errors) == 1 and "l-other" in errors[0] and "get_recipe" in errors[0]
    _, errors = _edit({"op": "remove", "line_id": "l-cheese"})
    assert errors == []


def test_a_unit_the_product_does_not_have_is_rejected_except_grams():
    _, errors = _edit({"op": "set_amount", "line_id": "l-cheese", "amount": 2, "unit": "dl"})
    assert len(errors) == 1 and "dl" in errors[0] and "forp" in errors[0]
    _, errors = _edit({"op": "set_amount", "line_id": "l-cheese", "amount": 200, "unit": "g"})
    assert errors == []
    _, errors = _edit({"op": "add", "label": "ost", "amount": 1, "unit": "st", "product": "off:15"})
    assert len(errors) == 1 and "st" in errors[0]
    _, errors = _edit({"op": "add", "label": "ost", "amount": 1, "unit": "forp", "product": "off:15"})
    assert errors == []


def test_a_swap_keeps_the_unit_only_when_the_new_product_has_it():
    no_pack = {k: v for k, v in NEW_CHEESE.items() if k != "package_g"}
    _, errors = _edit({"op": "swap_product", "line_id": "l-cheese", "product": no_pack})
    assert len(errors) == 1 and "forp" in errors[0]
    _, errors = _edit({"op": "swap_product", "line_id": "l-cheese", "product": no_pack,
                       "amount": 150, "unit": "g"})
    assert errors == []


def test_an_earlier_estimate_is_rejected():
    _, errors = _edit({"op": "swap_product", "line_id": "l-cheese", "product": "est:ost"})
    assert len(errors) == 1 and "new product" in errors[0]
    _, errors = _edit({"op": "swap_product", "line_id": "l-cheese", "product": NEW_CHEESE})
    assert errors == []


def test_an_operation_on_a_removed_line_and_removing_every_line_are_rejected():
    _, errors = _edit({"op": "remove", "line_id": "l-cheese"},
                      {"op": "set_label", "line_id": "l-cheese", "label": "ost"})
    assert len(errors) == 1 and "removed" in errors[0]
    _, errors = _edit({"op": "remove", "line_id": "l-cheese"}, {"op": "remove", "line_id": "l-tomato"})
    assert len(errors) == 1 and "at least one line" in errors[0]
    _, errors = _edit({"op": "remove", "line_id": "l-cheese"}, {"op": "remove", "line_id": "l-tomato"},
                      {"op": "add", "label": "ost", "amount": 1, "unit": "forp", "product": "off:15"})
    assert errors == []


def test_an_unknown_operation_and_no_operations_are_rejected():
    _, errors = _edit({"op": "rename", "line_id": "l-cheese"})
    assert len(errors) == 1 and "swap_product" in errors[0]
    _, errors = _edit()
    assert errors == ["no edits"]


def test_the_card_says_each_operation_in_plain_words_then_the_new_kcal_per_portion():
    edits, errors = _edit(
        {"op": "swap_product", "line_id": "l-cheese", "product": NEW_CHEESE},
        {"op": "set_amount", "line_id": "l-cheese", "amount": 2},
        {"op": "set_label", "line_id": "l-cheese", "label": "riven tacoost"},
        {"op": "remove", "line_id": "l-tomato"},
        {"op": "add", "label": "1 påse ost", "amount": 100, "unit": "g", "product": "off:15"},
    )
    assert errors == []
    card = edits.card('Ändra receptet "Tacos" (4 portioner):', servings=4)
    # (2 × 300 g + 100 g) × 350 kcal / 100 / 4 = 612.5 kcal
    assert card.splitlines() == [
        'Ändra receptet "Tacos" (4 portioner):',
        "- Byt produkt: riven ost → Riven ost tacomix (ny produkt)",
        "- Ändra mängd: riven ost 1 förp → 2 förp",
        "- Ändra text: riven ost → riven tacoost",
        "- Ta bort: Tomatoes",
        "- Lägg till: 1 påse ost — 100 g · Riven ost tacomix",
        "Per portion: 613 kcal · 42 g protein · 4 g kolhydrater · 47 g fett",
    ]


def test_the_card_has_no_kcal_line_while_a_legacy_line_is_left():
    edits, errors = _edit({"op": "set_amount", "line_id": "l-cheese", "amount": 2}, sv=False)
    assert errors == []
    assert edits.card('Edit the recipe "Tacos":', servings=4).splitlines() == [
        'Edit the recipe "Tacos":',
        "- Change amount: riven ost 1 förp → 2 förp",
    ]


def test_the_edited_line_set_is_what_accepting_saves():
    edits, errors = _edit(
        {"op": "swap_product", "line_id": "l-cheese", "product": "off:15", "amount": 200, "unit": "g"},
        {"op": "remove", "line_id": "l-tomato"},
        {"op": "add", "label": "extra ost", "amount": 1, "unit": "forp", "product": NEW_CHEESE},
    )
    assert errors == []
    assert edits.removed_ids == ["l-tomato"]
    assert [(e.id, e.line.food_id, e.line.amount, e.line.unit, e.line.label) for e in edits.changed] == [
        ("l-cheese", 15, 200, "g", "riven ost"),
    ]
    assert [(ln.label, ln.new_product is not None) for ln in edits.added] == [("extra ost", True)]


def test_edit_recipe_lines_is_in_both_adapters_with_an_executor():
    from api.pending_actions import _EXECUTORS
    from tests.test_create_recipe import _adapters

    for tools in _adapters():
        assert "propose_edit_recipe_lines" in tools
    src = Path(recipe_tools.__file__).read_text(encoding="utf-8")
    assert "recipe.edit_lines" in set(re.findall(r'kind="([a-z_.]+)"', src))
    assert "recipe.edit_lines" in _EXECUTORS


def test_the_agent_recipe_view_gives_each_line_an_id():
    from api.agent_core.tools import format_recipe_lines
    from api.recipe_lines import view_lines

    text = format_recipe_lines(view_lines(RECIPE, BY_ID, NAMES))
    assert text.splitlines() == [
        "  - riven ost: 1 forp · Cheddar riven (food_id=14, 150 g, line_id=l-cheese)",
        "  - Tomatoes: 200.0g (fdc_id=169998, line_id=l-tomato)",
    ]
