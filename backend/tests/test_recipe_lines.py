"""The shared recipe-line core (spec Seam 1): product lines on the shopping
list in whole packs, whole pieces or grams, beside unchanged legacy lines."""

import pytest

from api.recipe_lines import (
    Line,
    PlannedRecipe,
    Product,
    portion_text,
    product_shopping_lines,
    recipe_nutrition,
)
from api.servings import Per100

TACO_CHEESE = Product(id=1, name="Riven ost tacomix", food_group="Ost",
                      units={"forp": 300, "g": 1})


def _plan(*lines: Line, servings: int = 4, portions: float = 4) -> PlannedRecipe:
    return PlannedRecipe(lines=list(lines), servings=servings, portions=portions)


def _list(plans, products):
    return {it.name: it for it in product_shopping_lines(plans, {p.id: p for p in products})}


def test_600_g_of_a_300_g_pack_is_two_whole_packs():
    item = _list([_plan(Line(food_id=1, amount=600, unit="g", label="ost"))], [TACO_CHEESE])["Riven ost tacomix"]
    assert (item.display_quantity, item.display_unit, item.quantity_g) == (2, "förp", 600)


def test_amounts_always_round_up_to_whole_packs():
    item = _list([_plan(Line(food_id=1, amount=301, unit="g"))], [TACO_CHEESE])["Riven ost tacomix"]
    assert (item.display_quantity, item.display_unit, item.quantity_g) == (2, "förp", 310)


def test_a_product_without_a_pack_counts_whole_pieces():
    cucumber = Product(id=2, name="Gurka", food_group="Grönsaker", units={"st": 350, "g": 1})
    item = _list([_plan(Line(food_id=2, amount=1.5, unit="st"))], [cucumber])["Gurka"]
    assert (item.display_quantity, item.display_unit, item.quantity_g) == (2, "st", 530)


def test_a_product_with_neither_pack_nor_piece_counts_grams_rounded_up_to_10():
    mince = Product(id=3, name="Nötfärs", food_group="Kött", units={"g": 1})
    item = _list([_plan(Line(food_id=3, amount=455, unit="g"))], [mince])["Nötfärs"]
    assert (item.display_quantity, item.display_unit, item.quantity_g) == (460, "g", 460)


def test_amounts_scale_by_portions_over_servings():
    plan = _plan(Line(food_id=1, amount=2, unit="forp"), servings=4, portions=2)
    item = _list([plan], [TACO_CHEESE])["Riven ost tacomix"]
    assert (item.display_quantity, item.quantity_g) == (1, 300)


def test_two_lines_of_one_product_in_one_recipe_are_summed():
    plan = _plan(Line(food_id=1, amount=1, unit="forp", label="riven ost"),
                 Line(food_id=1, amount=100, unit="g", label="ost till nachos"))
    item = _list([plan], [TACO_CHEESE])["Riven ost tacomix"]
    assert (item.display_quantity, item.quantity_g) == (2, 400)


def test_the_same_product_across_two_recipes_is_summed():
    plans = [_plan(Line(food_id=1, amount=1, unit="forp")), _plan(Line(food_id=1, amount=1, unit="forp"))]
    items = product_shopping_lines(plans, {1: TACO_CHEESE})
    assert len(items) == 1 and (items[0].display_quantity, items[0].quantity_g) == (2, 600)


def test_two_different_products_are_never_merged():
    bearnaise = Product(id=10, name="Béarnaisesås", food_group="Såser", units={"forp": 250, "g": 1})
    kebab = Product(id=11, name="Kebabsås", food_group="Såser", units={"forp": 250, "g": 1})
    plans = [_plan(Line(food_id=10, amount=1, unit="forp")), _plan(Line(food_id=11, amount=1, unit="forp"))]
    items = _list(plans, [bearnaise, kebab])
    assert set(items) == {"Béarnaisesås", "Kebabsås"}
    assert all(it.display_quantity == 1 for it in items.values())


def test_a_product_line_and_a_legacy_line_are_never_merged():
    from api.shopping import legacy_items

    plan = _plan(Line(food_id=1, amount=1, unit="forp"), Line(fdc_id=173414, quantity_g=150))
    products = product_shopping_lines([plan], {1: TACO_CHEESE})
    legacy = legacy_items({173414: 150.0}, {173414: {"recipe"}}, {},
                          {173414: {"name": "Cheddar cheese", "category": "Dairy & Eggs"}}, {})
    assert [it.key for it in products] == ["food:1"]
    assert [it.key for it in legacy] == ["fdc:173414"]


def test_a_unit_the_product_no_longer_has_is_kept_with_its_label_and_amount():
    sauce = Product(id=12, name="Tacosås", food_group=None, units={"g": 1})
    item = _list([_plan(Line(food_id=12, amount=1, unit="burk", label="1 burk tacosås"))], [sauce])["Tacosås"]
    assert (item.display_quantity, item.display_unit, item.quantity_g) == (1, "burk", 0)
    assert item.note == "1 burk tacosås"


def test_an_unresolvable_line_beside_resolvable_ones_stays_in_the_note():
    plan = _plan(Line(food_id=1, amount=1, unit="forp"), Line(food_id=1, amount=2, unit="påse", label="2 påsar ost"))
    item = _list([plan], [TACO_CHEESE])["Riven ost tacomix"]
    assert (item.display_quantity, item.display_unit) == (1, "förp")
    assert item.note == "+ 2 påse; 2 påsar ost"


def test_a_gram_line_still_counts_when_the_product_has_lost_every_other_unit():
    plan = _plan(Line(food_id=1, amount=250, unit="g"))
    item = _list([plan], [Product(id=1, name="Riven ost tacomix", food_group=None, units={})])["Riven ost tacomix"]
    assert (item.display_quantity, item.display_unit) == (250, "g")


def test_product_lines_are_keyed_by_product_and_carry_no_usda_food():
    item = _list([_plan(Line(food_id=1, amount=1, unit="forp"))], [TACO_CHEESE])["Riven ost tacomix"]
    assert (item.key, item.food_id, item.fdc_id, item.source) == ("food:1", 1, None, "recipe")


def test_category_is_the_saved_section_else_the_food_groups_else_other():
    no_group = Product(id=13, name="Chips dip mix", food_group=None, units={"forp": 24, "g": 1})
    picked = Product(id=14, name="Tacosås", food_group=None, units={"forp": 230, "g": 1}, section="sauces")
    items = _list([_plan(Line(food_id=1, amount=1, unit="forp"), Line(food_id=13, amount=1, unit="forp"),
                         Line(food_id=14, amount=1, unit="forp"))],
                  [TACO_CHEESE, no_group, picked])
    assert items["Riven ost tacomix"].category == "cheese"
    assert items["Chips dip mix"].category == "other"
    assert items["Tacosås"].category == "sauces"


# --- Andreas's three dishes (.design/product-based-shopping-list.md, "His dishes") ---

def _p(pid: int, name: str, **units: float) -> Product:
    return Product(id=pid, name=name, food_group=None, units={**units, "g": 1})


HIS_PRODUCTS = {p.id: p for p in [
    _p(1, "Lövbiff"), _p(2, "Gurka", st=350), _p(3, "Körsbärstomater", forp=250),
    _p(4, "Kålmix", forp=500), _p(5, "Paprika röd", st=160),
    _p(6, "Rydbergs Béarnaisesås", forp=250), _p(7, "Tortillabröd large", forp=480),
    _p(8, "Nötfärs", forp=500), _p(9, "Tacokrydda", forp=28), _p(10, "Tacosås", forp=230),
    _p(11, "Gräddfil", forp=200), _p(12, "Chips dip mix", forp=24), _p(13, "Nachochips", forp=185),
    _p(14, "Riven ost tacomix", forp=300), _p(15, "Majs", forp=340), _p(16, "Avokado", st=200),
    _p(17, "Salladsost", forp=150), _p(18, "Kebabsås", forp=250),
]}


def _line(food_id: int, amount: float, unit: str, label: str) -> Line:
    return Line(food_id=food_id, amount=amount, unit=unit, label=label)


LOVBIFF = PlannedRecipe(servings=2, portions=2, lines=[  # 1 per night, solo, 2 nights
    _line(1, 700, "g", "lövbiff ~700 g"), _line(2, 1, "st", "gurka"), _line(3, 1, "forp", "tomater 1 pack"),
    _line(4, 1, "forp", "kålmix 1 påse"), _line(5, 1, "st", "paprika"),
    _line(6, 1, "forp", "Rydbergs Béarnaisesås 1 flaska"),
])
TACOS = PlannedRecipe(servings=4, portions=4, lines=[  # 2 people × 2 nights
    _line(7, 2, "forp", "tortillabröd large 2 pack"), _line(8, 1000, "g", "nötfärs 1 kg"),
    _line(9, 2, "forp", "tacokrydda 2 påsar"), _line(10, 1, "forp", "tacosås 1 burk"),
    _line(11, 1, "forp", "gräddfil 2 dl"), _line(11, 1, "forp", "gräddfil 2 dl till dippen"),
    _line(12, 2, "forp", "chips dip mix 2 påsar"), _line(13, 1, "forp", "nachochips 1 påse"),
    _line(14, 1, "forp", "riven ost, stor påse"), _line(2, 2, "st", "gurka 2"),
    _line(3, 2, "forp", "tomater 2 pack"), _line(15, 1, "forp", "majs 1 burk"),
    _line(16, 2, "st", "avokado 2"),
])
KEBAB = PlannedRecipe(servings=2, portions=2, lines=[  # solo; kebab and tortillas are at home
    _line(2, 1, "st", "gurka"), _line(3, 1, "forp", "tomater 1 pack"), _line(4, 1, "forp", "kålmix 1 påse"),
    _line(5, 1, "st", "paprika"), _line(17, 1, "forp", "salladsost 1 pack"),
    _line(18, 1, "forp", "kebabsås 1 flaska"),
])


def test_his_three_dishes_make_his_weeks_list_in_whole_packs():
    items = product_shopping_lines([LOVBIFF, TACOS, KEBAB], HIS_PRODUCTS)
    got = {it.name: (it.display_quantity, it.display_unit) for it in items}
    assert got == {
        "Lövbiff": (700, "g"),
        "Gurka": (4, "st"),
        "Körsbärstomater": (4, "förp"),
        "Kålmix": (2, "förp"),
        "Paprika röd": (2, "st"),
        "Rydbergs Béarnaisesås": (1, "förp"),
        "Kebabsås": (1, "förp"),
        "Tortillabröd large": (2, "förp"),
        "Nötfärs": (2, "förp"),
        "Tacokrydda": (2, "förp"),
        "Tacosås": (1, "förp"),
        "Gräddfil": (2, "förp"),
        "Chips dip mix": (2, "förp"),
        "Nachochips": (1, "förp"),
        "Riven ost tacomix": (1, "förp"),
        "Majs": (1, "förp"),
        "Avokado": (2, "st"),
        "Salladsost": (1, "förp"),
    }
    assert all(it.note is None for it in items)


# --- Readers: the agent's recipe view ---

def test_agent_recipe_view_shows_product_lines_beside_legacy_lines():
    from api.agent_core.tools import format_recipe_lines
    from api.recipe_lines import view_lines

    lines = [
        _line(13, 1, "forp", "1 påse nachochips"),
        _line(14, 1, "burk", "riven ost"),
        Line(fdc_id=169998, quantity_g=200.0),
    ]
    text = format_recipe_lines(view_lines(lines, HIS_PRODUCTS, {169998: "Tomatoes"}))
    assert text.splitlines() == [
        "  - 1 påse nachochips: 1 forp · Nachochips (food_id=13, 185 g)",
        "  - riven ost: 1 burk · Riven ost tacomix (food_id=14, unit not on the product)",
        "  - Tomatoes: 200.0g (fdc_id=169998)",
    ]


def test_agent_shopping_list_shows_product_names_with_packs_and_grams():
    from api.agent_core.shopping_tools import format_shopping_list
    from api.models import ShoppingListCategory, ShoppingListOut

    items = product_shopping_lines([TACOS], HIS_PRODUCTS)
    out = ShoppingListOut(categories=[ShoppingListCategory(category="Övrigt", sort_index=0, items=items)],
                          missing_recipes=[])
    text = format_shopping_list(out, {"food:13"}, "2026-12-14", "2026-12-20")
    assert "[x] Nachochips — 1 förp (190 g)" in text  # grams round up to 10 g
    assert "[ ] Nötfärs — 2 förp (1000 g)" in text
    assert "[ ] Avokado — 2 st (400 g)" in text
    assert "Taco shells" not in text


# --- kcal (and protein/carbs/fat) per portion from the products ---

CHEESE_N = Product(id=1, name="Riven ost tacomix", food_group="Ost", units={"forp": 300, "g": 1},
                   per100=Per100(kcal=350, protein_g=25, carbs_g=2, fat_g=28))
MINCE_N = Product(id=2, name="Nötfärs", food_group="Kött", units={"g": 1},
                  per100=Per100(kcal=200, protein_g=20, carbs_g=0, fat_g=13))
PRODUCTS_N = {1: CHEESE_N, 2: MINCE_N}


def test_an_all_product_recipe_has_kcal_and_macros_per_portion_from_its_products():
    lines = [Line(food_id=1, amount=1, unit="forp"), Line(food_id=2, amount=500, unit="g")]
    n = recipe_nutrition(lines, PRODUCTS_N, servings=4)
    assert n is not None
    assert (n.kcal, n.protein_g, n.carbs_g, n.fat_g) == pytest.approx((512.5, 43.75, 1.5, 37.25))
    assert portion_text(n, sv=True) == "Per portion: 513 kcal · 44 g protein · 2 g kolhydrater · 37 g fett"
    assert portion_text(n, sv=False) == "Per serving: 513 kcal · 44 g protein · 2 g carbs · 37 g fat"


def test_one_legacy_line_makes_the_recipe_have_no_kcal_per_portion():
    lines = [Line(food_id=1, amount=1, unit="forp"), Line(fdc_id=169998, quantity_g=200.0)]
    assert recipe_nutrition(lines, PRODUCTS_N, servings=4) is None


def test_a_unit_the_product_no_longer_has_makes_the_recipe_have_no_kcal_per_portion():
    lines = [Line(food_id=1, amount=1, unit="burk"), Line(food_id=2, amount=500, unit="g")]
    assert recipe_nutrition(lines, PRODUCTS_N, servings=4) is None


def test_a_recipe_with_no_lines_has_no_kcal_per_portion():
    assert recipe_nutrition([], PRODUCTS_N, servings=4) is None
    assert portion_text(None, sv=True) is None
