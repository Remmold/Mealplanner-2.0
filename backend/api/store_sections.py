"""Store sections: the shopping list's groups, in the order a Swedish grocery
store is walked. Every line gets one, whatever kind it is: a product line from
its saved section or its Livsmedelsverket group, a legacy line from its
curated category or USDA group. The id is what the list sends; the app and
the agent show the label.
"""

from __future__ import annotations

from typing import Literal

# (id, Swedish label, English label), in walking order.
SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("produce", "Frukt & grönt", "Fruit & veg"),
    ("texmex", "Tex-Mex", "Tex-Mex"),
    ("bread", "Bröd", "Bread"),
    ("meat", "Kött & fågel", "Meat & poultry"),
    ("deli", "Chark", "Deli meats"),
    ("fish", "Fisk & skaldjur", "Fish & seafood"),
    ("vegetarian", "Vego", "Vegetarian"),
    ("dairy", "Mejeri & ägg", "Dairy & eggs"),
    ("cheese", "Ost", "Cheese"),
    ("ready_meals", "Färdigmat", "Ready meals"),
    ("pasta_rice", "Pasta, ris & mjöl", "Pasta, rice & flour"),
    ("tins", "Konserver & baljväxter", "Tins & pulses"),
    ("spices", "Kryddor & buljong", "Spices & stock"),
    ("sauces", "Såser & smaksättare", "Sauces & condiments"),
    ("baking", "Bakning, olja & socker", "Baking, oil & sugar"),
    ("breakfast", "Frukost & sylt", "Breakfast & jam"),
    ("snacks", "Snacks & godis", "Snacks & sweets"),
    ("drinks", "Dryck", "Drinks"),
    ("frozen", "Fryst", "Frozen"),
    ("other", "Övrigt", "Other"),
)

SectionId = Literal[
    "produce", "texmex", "bread", "meat", "deli", "fish", "vegetarian", "dairy", "cheese",
    "ready_meals", "pasta_rice", "tins", "spices", "sauces", "baking", "breakfast",
    "snacks", "drinks", "frozen", "other",
]

SECTION_IDS: tuple[str, ...] = tuple(s for s, _, _ in SECTIONS)
SECTION_ORDER: dict[str, int] = {s: i for i, s in enumerate(SECTION_IDS)}
OTHER = "other"

_SLV_GROUPS: dict[str, tuple[str, ...]] = {
    "produce": (
        "Grönsaker och svamp", "Frukt och bär", "Potatis och stärkelserika rötter",
        "Grönsaker, rotfrukter och svamp",
    ),
    "bread": (
        "Jäst bröd", "Ojäst bröd", "Övriga bröd", "Bageriprodukter, söta och/eller feta",
        "Söta kakor",
    ),
    "meat": ("Rött kött", "Fågel", "Innanmat och inälvsmat", "Kött eller köttprodukter"),
    "deli": ("Korv eller liknande produkt", "Konserverat kött"),
    "fish": ("Fisk", "Fisk och skaldjur", "Fisk- och skaldjursprodukt"),
    "vegetarian": ("Vegetariska produkter",),
    "dairy": (
        "Mjölk", "Fil och yoghurt", "Grädde", "Mejeriprodukter", "Övriga mjölkprodukter",
        "Vegetabiliska mejeriprodukter", "Smör", "Margarin och blandade fetter", "Ägg",
        "Dessert", "Dessertsås",
    ),
    "cheese": (
        "Hårdost", "Halvhård ost", "Mjukost", "Lagrad ost", "Färskost", "Ost",
        "Övriga ostprodukter",
    ),
    "ready_meals": (
        "Kötträtt", "Fisk- och skaldjursrätt", "Grönsaksrätter", "Potatisrätter", "Pastarätter",
        "Baljväxträtter", "Äggrätter", "Svamprätter", "Matpaj eller pizza", "Soppa",
        "Färdigsallad", "Smörgåsar", "Maträtter och efterrätter",
        "Livsmedelsrätter och ingredienser",
        "Cerealierätter t.ex. klimp, risotto, pannkakor med fyllning, couscous, smörgåsar",
        "Pannkaka eller våffla",
    ),
    "pasta_rice": (
        "Pasta och liknande produkter", "Ris eller annat spannmål",
        "Cerealier eller cerealielika mjölprodukter och derivat",
        "Spannmål och spannmålsprodukter",
    ),
    "tins": ("Grönsaksprodukter", "Baljväxter", "Processad frukt och bär", "Chutney eller pickle"),
    "spices": ("Krydda", "Kryddning eller extrakt", "Smakämne eller essencer"),
    "sauces": (
        "Smaksättare, tex ketchup, sojasås, senap", "Dressing, majonnäs", "Sås i maträtt",
        "Kryddor smaksättare dressing röror",
    ),
    "baking": (
        "Vegetabiliskt fett och olja", "Andra djurfetter", "Socker, honung eller sirap",
        "Baknings ingrediens", "Nöt, frö eller kärna", "Nöt eller frö produkt",
    ),
    "breakfast": ("Frukostflingor", "Sylt eller marmelad"),
    "snacks": (
        "Snacks", "Choklad eller chokladprodukt", "Konfekt och annan sockerprodukt dvs ej choklad",
        "Socker och söta livsmedel",
    ),
    "drinks": (
        "Dryck utan alkohol", "Juice och nektar", "Kaffe, te och kakao", "Läsk", "Vatten",
        "Öl eller maltdryck", "Cider och liknande drycker", "Vin och vinliknande drycker",
        "Likör eller sprit",
    ),
    "frozen": ("Glass och annan frusen dessert med mejeriprodukter",),
    "other": ("Kosttillskott och hälsopreparat", "Ersättningar för spädbarn", "Övriga livsmedel"),
}
SLV_GROUP_SECTION: dict[str, str] = {
    group.strip(): section for section, groups in _SLV_GROUPS.items() for group in groups
}

# The curated catalogue's categories (legacy lines).
CATEGORY_SECTION: dict[str, str] = {
    "Fruits": "produce", "Vegetables": "produce", "Dairy & Eggs": "dairy",
    "Meat & Poultry": "meat", "Fish & Seafood": "fish", "Protein": "vegetarian",
    "Grains": "pasta_rice", "Legumes & Nuts": "tins", "Oils & Fats": "baking",
    "Sauces & Condiments": "sauces", "Seasonings": "spices", "Other": "other",
}

# USDA food groups, for legacy foods outside the curated catalogue.
USDA_GROUP_SECTION: dict[str, str] = {
    "Dairy and Egg Products": "dairy",
    "Poultry Products": "meat", "Beef Products": "meat", "Pork Products": "meat",
    "Lamb, Veal, and Game Products": "meat",
    "Sausages and Luncheon Meats": "deli",
    "Finfish and Shellfish Products": "fish",
    "Vegetables and Vegetable Products": "produce", "Fruits and Fruit Juices": "produce",
    "Baked Products": "bread",
    "Cereal Grains and Pasta": "pasta_rice",
    "Breakfast Cereals": "breakfast",
    "Legumes and Legume Products": "tins",
    "Nut and Seed Products": "baking", "Fats and Oils": "baking", "Sweets": "baking",
    "Spices and Herbs": "spices",
    "Soups, Sauces, and Gravies": "sauces",
    "Snacks": "snacks",
    "Beverages": "drinks",
    "Meals, Entrees, and Side Dishes": "ready_meals", "Fast Foods": "ready_meals",
    "Restaurant Foods": "ready_meals",
}

_FRESH_HERBS = ("vitlök", "persilja")


def _by_name(section: str, name: str) -> str:
    """Groups that mix two shelves: fresh herbs among the dried spices, frozen
    veg and berries among the tins."""
    lowered = name.lower()
    if section == "spices" and ("färsk" in lowered or lowered.startswith(_FRESH_HERBS)):
        return "produce"
    if section in ("produce", "tins") and ("fryst" in lowered or "frysta" in lowered):
        return "frozen"
    return section


def section_for_product(section: str | None, food_group: str | None, name: str = "") -> str:
    """A product's saved section, else its Livsmedelsverket group's, else other."""
    if section in SECTION_ORDER:
        return section
    mapped = SLV_GROUP_SECTION.get((food_group or "").strip())
    return _by_name(mapped, name) if mapped else OTHER


def section_for_category(category: str | None) -> str:
    return CATEGORY_SECTION.get(category or "", OTHER)


def section_for_usda_group(food_group: str | None) -> str:
    return USDA_GROUP_SECTION.get(food_group or "", OTHER)


def section_sort_index(section: str, layout: dict[str, int]) -> float:
    """The household's saved position wins, else the default walking order. A
    section added after the layout was saved goes just after the nearest
    section before it in the default order that the layout has."""
    if not layout:
        return SECTION_ORDER.get(section, len(SECTION_ORDER))
    if section in layout:
        return layout[section]
    for prev in reversed(SECTION_IDS[: SECTION_ORDER.get(section, len(SECTION_IDS))]):
        if prev in layout:
            return layout[prev] + 0.5
    return -0.5


def layout_error(sections: list[str]) -> str | None:
    """Why a saved section order is invalid, or None."""
    if not sections:
        return "At least one section required"
    unknown = [s for s in sections if s not in SECTION_ORDER]
    if unknown:
        return f"Unknown sections: {', '.join(unknown)}"
    if len(set(sections)) != len(sections):
        return "Duplicate sections"
    return None


def section_label(section: str, sv: bool = True) -> str:
    for sid, label_sv, label_en in SECTIONS:
        if sid == section:
            return label_sv if sv else label_en
    return section
