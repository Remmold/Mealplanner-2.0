"""Recipe lines: the one place that reads them (ADR 0001).

A recipe line is either a product line (a product from hearth.foods, an amount
in one of its units, and the recipe's own wording) or a legacy line (a USDA
food and grams). Everything here is pure: plain data in, lines out. The
loaders at the bottom fetch that plain data for the readers.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field, replace

from pydantic import ValidationError

from api.food_catalog import _FOOD_COLS, CustomFoodIn, food_from_row, packaged_servings
from api.models import ShoppingListItem
from api.servings import UNITS, Food, Per100
from api.store_sections import SECTION_ORDER, section_for_product

# Shopping list display unit, in order of preference, with its list label.
SHOPPING_UNITS: tuple[tuple[str, str], ...] = (("forp", "förp"), ("st", "st"))
GRAMS_STEP = 10


@dataclass(frozen=True)
class Product:
    id: int
    name: str
    food_group: str | None
    units: dict[str, float]  # unit code -> grams of one
    per100: Per100 | None = None
    section: str | None = None  # the store section saved on the product


@dataclass(frozen=True)
class Line:
    label: str | None = None
    food_id: int | None = None
    amount: float | None = None
    unit: str | None = None
    fdc_id: int | None = None
    quantity_g: float | None = None
    id: str | None = None  # the recipe line row's id, when read from the database

    @property
    def is_product(self) -> bool:
        return self.food_id is not None


@dataclass(frozen=True)
class PlannedRecipe:
    lines: list[Line]
    servings: int
    portions: float

    @property
    def scale(self) -> float:
        return self.portions / max(self.servings or 4, 1)


def product_line_key(food_id: int) -> str:
    return f"food:{food_id}"


def line_grams(line: Line, product: Product | None) -> float | None:
    """Grams of a product line from the product's current units, or None when
    the unit can't be resolved (the product no longer has it and it isn't g)."""
    if line.amount is None or line.unit is None:
        return None
    if line.unit == "g":
        return float(line.amount)
    if product is None or line.unit not in product.units:
        return None
    return float(line.amount) * product.units[line.unit]


def _ceil(value: float, step: float = 1) -> float:
    # round() first so 2.0000000001 packs (float noise) stays 2.
    return math.ceil(round(value / step, 6)) * step


@dataclass
class _ProductTotal:
    grams: float = 0.0
    unresolved: dict[str, float] = field(default_factory=dict)  # unit -> scaled amount
    labels: list[str] = field(default_factory=list)


def product_shopping_lines(
    recipes: list[PlannedRecipe], products: dict[int, Product],
) -> list[ShoppingListItem]:
    """Shopping list lines for the product lines of the planned recipes: one
    per product id, grams summed × portions ÷ servings, shown in whole packs,
    else whole pieces, else grams rounded up to 10 g. Legacy lines are left to
    the legacy path. A line whose unit can't be resolved is never dropped: its
    amount is kept (on the product's line, or as the line when it's the only one)."""
    totals: dict[int, _ProductTotal] = defaultdict(_ProductTotal)
    for recipe in recipes:
        for line in recipe.lines:
            if not line.is_product:
                continue
            assert line.food_id is not None
            total = totals[line.food_id]
            grams = line_grams(line, products.get(line.food_id))
            if grams is not None:
                total.grams += grams * recipe.scale
            else:
                unit = line.unit or "?"
                total.unresolved[unit] = total.unresolved.get(unit, 0) + (line.amount or 0) * recipe.scale
                if line.label:
                    total.labels.append(line.label)

    items: list[ShoppingListItem] = []
    for food_id, total in totals.items():
        product = products.get(food_id)
        name = product.name if product else (total.labels[0] if total.labels else f"#{food_id}")
        category = section_for_product(
            product.section if product else None, product.food_group if product else None, name,
        )
        unresolved = [(unit, _ceil(amount)) for unit, amount in total.unresolved.items()]

        if total.grams > 0 or not unresolved:
            grams = _ceil(total.grams, GRAMS_STEP)
            units = product.units if product else {}
            unit_label, unit_grams = next(
                ((label, units[code]) for code, label in SHOPPING_UNITS if code in units),
                ("g", None),
            )
            quantity = grams if unit_grams is None else _ceil(total.grams / unit_grams)
        else:
            grams = 0
            (unit_label, quantity), unresolved = unresolved[0], unresolved[1:]

        parts = [f"+ {amount:g} {unit}" for unit, amount in unresolved]
        parts += list(dict.fromkeys(total.labels))
        note = "; ".join(parts) or None

        items.append(ShoppingListItem(
            key=product_line_key(food_id),
            food_id=food_id,
            fdc_id=None,
            name=name,
            category=category,
            quantity_g=grams,
            display_quantity=quantity,
            display_unit=unit_label,
            source="recipe",
            note=note,
        ))
    return items


def shown_amount(item: ShoppingListItem) -> str:
    """ "2 förp (600 g)" for a product line in packs or pieces, else "450 g"."""
    text = f"{item.display_quantity:g} {item.display_unit}"
    if item.food_id is not None and item.display_unit != "g" and item.quantity_g > 0:
        text += f" ({item.quantity_g:g} g)"
    return text


@dataclass(frozen=True)
class LineView:
    """One recipe line as a reader shows it: the product's name for a product
    line, the USDA/catalogue name for a legacy line. grams is None when a
    product line's unit can't be resolved."""

    label: str | None
    name: str | None
    amount: float | None
    unit: str | None
    grams: float | None
    food_id: int | None
    fdc_id: int | None
    id: str | None = None


def view_lines(
    lines: list[Line], products: dict[int, Product], legacy_names: dict[int, str],
) -> list[LineView]:
    views: list[LineView] = []
    for line in lines:
        if line.is_product:
            assert line.food_id is not None
            product = products.get(line.food_id)
            grams = line_grams(line, product)
            views.append(LineView(
                label=line.label, name=product.name if product else None,
                amount=line.amount, unit=line.unit,
                grams=round(grams, 1) if grams is not None else None,
                food_id=line.food_id, fdc_id=None, id=line.id,
            ))
        else:
            views.append(LineView(
                label=line.label, name=legacy_names.get(line.fdc_id) if line.fdc_id is not None else None,
                amount=None, unit=None,
                grams=line.quantity_g, food_id=None, fdc_id=line.fdc_id, id=line.id,
            ))
    return views


# ----------------------------------------------------------------------------
# Nutrition per portion of a recipe whose lines are all product lines:
# Σ line grams × product per-100 g ÷ 100 ÷ servings. Any legacy or
# unresolvable line (or a product without values) means there is none.
# ----------------------------------------------------------------------------


@dataclass(frozen=True)
class PortionNutrition:
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float


def _per_portion(
    parts: list[tuple[float | None, Per100 | None]], servings: int,
) -> PortionNutrition | None:
    known = [(g, p) for g, p in parts if g is not None and p is not None]
    if not parts or len(known) < len(parts) or servings < 1:
        return None

    def total(value) -> float:
        return sum(g * value(p) for g, p in known) / 100 / servings

    return PortionNutrition(kcal=total(lambda p: p.kcal), protein_g=total(lambda p: p.protein_g),
                            carbs_g=total(lambda p: p.carbs_g), fat_g=total(lambda p: p.fat_g))


def recipe_nutrition(
    lines: list[Line], products: dict[int, Product], servings: int,
) -> PortionNutrition | None:
    parts: list[tuple[float | None, Per100 | None]] = []
    for line in lines:
        if not line.is_product:
            return None
        assert line.food_id is not None
        product = products.get(line.food_id)
        parts.append((line_grams(line, product), product.per100 if product else None))
    return _per_portion(parts, servings)


def proposed_nutrition(lines: list[ProposedLine], servings: int) -> PortionNutrition | None:
    return _per_portion([(ln.grams, ln.per100) for ln in lines], servings)


def _whole(value: float) -> int:
    return math.floor(value + 0.5)  # half up: 512.5 kcal shows 513


def kcal_per_portion(n: PortionNutrition | None) -> int | None:
    return _whole(n.kcal) if n is not None else None


def portion_text(n: PortionNutrition | None, sv: bool) -> str | None:
    """ "Per portion: 513 kcal · 44 g protein · 2 g kolhydrater · 37 g fett"."""
    if n is None:
        return None
    head, carbs, fat = ("Per portion", "kolhydrater", "fett") if sv else ("Per serving", "carbs", "fat")
    return (f"{head}: {_whole(n.kcal)} kcal · {_whole(n.protein_g)} g protein · "
            f"{_whole(n.carbs_g)} g {carbs} · {_whole(n.fat_g)} g {fat}")


# ----------------------------------------------------------------------------
# A proposed line set (create recipe in chat): each line is
# {label, amount, unit, product}, product being a food key from the food search
# or a new product {name, brand?, package_g?, portion_g?, kcal_per_100g,
# protein/carbs/fat_per_100g, is_drink?, section} checked with the tracker's own
# bounds; a section outside the store sections is dropped (the list says other).
# ----------------------------------------------------------------------------

PRODUCT_KEY_SOURCES = ("slv", "off", "custom")
AMOUNT_MIN = 0.01
AMOUNT_MAX = 10000
MEAL_TYPES = ("breakfast", "lunch", "dinner")
SERVINGS_MAX = 50
TEXT_MAX = 200  # a recipe name or line label
STEP_MAX = 1000
STEPS_MAX = 50


class LineError(ValueError):
    pass


@dataclass(frozen=True)
class ProposedLine:
    label: str
    amount: float
    unit: str
    product_name: str
    units: dict[str, float]
    food_id: int | None = None  # an existing product
    new_product: CustomFoodIn | None = None  # a product accepting will create
    per100: Per100 | None = None
    section: str | None = None  # the new product's store section

    @property
    def grams(self) -> float | None:
        unit_g = 1.0 if self.unit == "g" else self.units.get(self.unit)
        return self.amount * unit_g if unit_g is not None else None


def new_product_body(raw: dict) -> CustomFoodIn:
    """The agent's new-product shape as the tracker's create-product input, so
    the same bounds apply. Raises pydantic's ValidationError."""
    return CustomFoodIn(
        name=raw.get("name") or "", brand=raw.get("brand") or None,
        kcal=raw.get("kcal_per_100g"),
        protein_g=raw.get("protein_per_100g") or 0, carbs_g=raw.get("carbs_per_100g") or 0,
        fat_g=raw.get("fat_per_100g") or 0,
        package_g=raw.get("package_g"), serving_g=raw.get("portion_g"),
        liquid=bool(raw.get("is_drink")),
    )


def new_product_units(body: CustomFoodIn) -> dict[str, float]:
    """The units the product will have once created, as the food search shows them."""
    servings, default = packaged_servings(body.serving_g, body.package_g, body.liquid)
    food = Food(key="custom:new", name=body.name, per100=Per100(kcal=body.kcal),
                servings=servings, default_unit=default)
    return {s.unit: s.grams for s in food.servings}


def _bounds_error(e: ValidationError) -> str:
    agent_names = {"kcal": "kcal_per_100g", "protein_g": "protein_per_100g",
                   "carbs_g": "carbs_per_100g", "fat_g": "fat_per_100g",
                   "serving_g": "portion_g", "liquid": "is_drink"}
    return "; ".join(
        f"{agent_names.get(str(x['loc'][0]), x['loc'][0]) if x['loc'] else 'product'}: {x['msg']}"
        for x in e.errors()
    )


def _amount(value) -> float:
    """The amount as the recipe stores it (numeric(10,2)), so the card shows
    what accepting saves."""
    try:
        amount = round(float(value), 2)
    except (TypeError, ValueError):
        raise LineError("amount must be a number") from None
    if not AMOUNT_MIN <= amount <= AMOUNT_MAX:
        raise LineError(f"amount must be at least {AMOUNT_MIN} and at most {AMOUNT_MAX}")
    return amount


def _label(value) -> str:
    label = str(value or "").strip()
    if len(label) > TEXT_MAX:
        raise LineError(f"label must be at most {TEXT_MAX} characters")
    return label


def _check_unit(name: str, units: dict[str, float], unit: str) -> None:
    if unit != "g" and unit not in units:
        have = ", ".join(sorted({*units, "g"}))
        raise LineError(f"{name} has no unit {unit!r}; use one of: {have}")


def _product(product, products: dict[str, Product]) -> ProposedLine:
    """The product a line names (a food key or a new product), as a line
    without label, amount or unit yet."""
    if isinstance(product, dict):
        try:
            body = new_product_body(product)
        except ValidationError as e:
            raise LineError(f"new product {product.get('name')!r}: {_bounds_error(e)}") from None
        return ProposedLine(
            label="", amount=0, unit="", product_name=body.name.strip(),
            units=new_product_units(body), new_product=body,
            section=product.get("section") if product.get("section") in SECTION_ORDER else None,
            per100=Per100(kcal=body.kcal, protein_g=body.protein_g,
                          carbs_g=body.carbs_g, fat_g=body.fat_g),
        )
    if isinstance(product, str):
        key = product.strip()
        source, _, source_id = key.partition(":")
        if source == "est":
            raise LineError(
                f"{key} is an earlier estimate, not a product: write it as a new product "
                "(name, package_g, kcal_per_100g and protein/carbs/fat per 100 g) instead"
            )
        if source not in PRODUCT_KEY_SOURCES or not source_id or key not in products:
            raise LineError(f"no product with food key {key!r}; use a food_key from search_foods")
        return _existing(products[key])
    raise LineError("product must be a food key from search_foods or a new product")


def _existing(found: Product) -> ProposedLine:
    return ProposedLine(label="", amount=0, unit="", product_name=found.name, units=found.units,
                        food_id=found.id, per100=found.per100)


def check_line(raw: dict, products: dict[str, Product]) -> ProposedLine:
    """One proposed line, checked against the products it may name (by food key).
    Raises LineError saying what to change."""
    label = _label(raw.get("label"))
    amount = _amount(raw.get("amount"))
    unit = str(raw.get("unit") or "").strip()
    target = _product(raw.get("product"), products)
    _check_unit(target.product_name, target.units, unit)
    return replace(target, label=label or target.product_name, amount=amount, unit=unit)


def check_lines(
    raws: list[dict], products: dict[str, Product],
) -> tuple[list[ProposedLine], list[str]]:
    """Every proposed line checked; errors name the line (1-based) and its label."""
    if not raws:
        return [], ["a recipe needs at least one line"]
    lines: list[ProposedLine] = []
    errors: list[str] = []
    for i, raw in enumerate(raws, 1):
        try:
            lines.append(check_line(raw, products))
        except LineError as e:
            errors.append(f"line {i} ({raw.get('label') or '?'}): {e}")
    return lines, errors


def check_recipe(
    name: str, servings: int, meal_type: str | None, instructions: list[str] | None = None,
) -> list[str]:
    errors = []
    if not isinstance(name, str) or not name.strip():
        errors.append("the recipe needs a name")
    elif len(name.strip()) > TEXT_MAX:
        errors.append(f"the name must be at most {TEXT_MAX} characters")
    if instructions is not None:
        if not isinstance(instructions, list) or not all(isinstance(s, str) for s in instructions):
            errors.append("instructions must be a list of steps")
        elif len(instructions) > STEPS_MAX or any(len(s) > STEP_MAX for s in instructions):
            errors.append(f"instructions: at most {STEPS_MAX} steps of at most {STEP_MAX} characters")
    if not 1 <= int(servings) <= SERVINGS_MAX:
        errors.append(f"servings must be 1 to {SERVINGS_MAX}")
    if meal_type is not None and meal_type not in MEAL_TYPES:
        errors.append(f"meal_type must be one of: {', '.join(MEAL_TYPES)}")
    return errors


def product_keys(raws: list[dict]) -> list[str]:
    return [r["product"].strip() for r in raws if isinstance(r.get("product"), str)]


NEW_PRODUCT_MARK = "(ny produkt)"


def _unit_text(unit: str) -> str:
    short = dict(SHOPPING_UNITS)
    return short.get(unit) or (UNITS[unit][0] if unit in UNITS else unit)


def card_line(line: ProposedLine) -> str:
    """ "1 påse nachochips — 1 förp · Nachochips Santa Maria", new products marked."""
    text = f"{line.label} — {line.amount:g} {_unit_text(line.unit)} · {line.product_name}"
    return f"{text} {NEW_PRODUCT_MARK}" if line.new_product is not None else text


def recipe_card(
    head: str, lines: list[ProposedLine], kcal_line: str | None = None,
) -> str:
    """The approval card: a heading, every line, then kcal per portion."""
    return "\n".join([head, *(f"- {card_line(ln)}" for ln in lines), *([kcal_line] if kcal_line else [])])


# ----------------------------------------------------------------------------
# Editing a recipe's lines in chat: a list of operations on its current lines
# (by line id). swap_product / set_amount / set_label work on product lines
# only; remove works on any line; add takes the same shape as a created line.
# ----------------------------------------------------------------------------

EDIT_OPS = ("swap_product", "set_amount", "set_label", "remove", "add")

_OP_WORDS = {
    "swap_product": ("Byt produkt", "Swap product"),
    "set_amount": ("Ändra mängd", "Change amount"),
    "set_label": ("Ändra text", "Change wording"),
    "remove": ("Ta bort", "Remove"),
    "add": ("Lägg till", "Add"),
}


@dataclass(frozen=True)
class EditedLine:
    id: str
    line: ProposedLine | None  # None: a legacy line, kept as it is
    name: str  # what the card calls the line
    changed: bool = False
    removed: bool = False


@dataclass(frozen=True)
class LineEdits:
    existing: list[EditedLine]
    added: list[ProposedLine]
    steps: list[str]  # one plain-words card line per operation

    @property
    def changed(self) -> list[EditedLine]:
        return [e for e in self.existing if e.changed and not e.removed]

    @property
    def removed_ids(self) -> list[str]:
        return [e.id for e in self.existing if e.removed]

    def nutrition(self, servings: int) -> PortionNutrition | None:
        kept = [e.line for e in self.existing if not e.removed]
        if any(ln is None for ln in kept):
            return None
        return proposed_nutrition([ln for ln in kept if ln is not None] + self.added, servings)

    def card(self, head: str, servings: int, sv: bool = True) -> str:
        kcal_line = portion_text(self.nutrition(servings), sv)
        return "\n".join([head, *(f"- {s}" for s in self.steps), *([kcal_line] if kcal_line else [])])


def _amount_text(amount: float, unit: str) -> str:
    return f"{amount:g} {_unit_text(unit)}"


def _new_mark(line: ProposedLine) -> str:
    return f" {NEW_PRODUCT_MARK}" if line.new_product is not None else ""


def _current(line: Line, by_id: dict[int, Product], legacy_names: dict[int, str]) -> EditedLine:
    assert line.id is not None
    if not line.is_product:
        name = line.label or (legacy_names.get(line.fdc_id) if line.fdc_id is not None else None)
        return EditedLine(id=line.id, line=None, name=name or f"fdc_id={line.fdc_id}")
    assert line.food_id is not None
    product = by_id.get(line.food_id) or Product(
        id=line.food_id, name=f"#{line.food_id}", food_group=None, units={})
    current = replace(_existing(product), label=line.label or product.name,
                      amount=line.amount or 0, unit=line.unit or "g")
    return EditedLine(id=line.id, line=current, name=current.label)


def _apply_op(
    op: dict, lines: dict[str, EditedLine], added: list[ProposedLine],
    by_key: dict[str, Product], sv: bool,
) -> str:
    """Apply one operation to the working line set; returns its card line."""
    kind = op.get("op")
    if kind not in EDIT_OPS:
        raise LineError(f"op must be one of: {', '.join(EDIT_OPS)}")
    words = _OP_WORDS[kind][0 if sv else 1]

    if kind == "add":
        line = check_line(op, by_key)
        added.append(line)
        return f"{words}: {card_line(line)}"

    line_id = str(op.get("line_id") or "")
    entry = lines.get(line_id)
    if entry is None:
        raise LineError(f"no line {line_id!r} in this recipe; use a line_id from get_recipe")
    if entry.removed:
        raise LineError(f"line {entry.name!r} was already removed")
    if kind == "remove":
        lines[line_id] = replace(entry, removed=True)
        return f"{words}: {entry.name}"
    if entry.line is None:
        raise LineError(f"{entry.name!r} is a legacy (USDA) line: it can only be removed")

    old = entry.line
    if kind == "set_label":
        label = _label(op.get("label"))
        if not label:
            raise LineError("label must not be empty")
        new = replace(old, label=label)
        text = f"{words}: {old.label} → {label}"
    elif kind == "set_amount":
        unit = str(op.get("unit") or old.unit).strip()
        _check_unit(old.product_name, old.units, unit)
        new = replace(old, amount=_amount(op.get("amount")), unit=unit)
        text = f"{words}: {old.label} {_amount_text(old.amount, old.unit)} → {_amount_text(new.amount, new.unit)}"
    else:
        target = _product(op.get("product"), by_key)
        amount = _amount(op["amount"]) if op.get("amount") is not None else old.amount
        unit = str(op.get("unit") or old.unit).strip()
        _check_unit(target.product_name, target.units, unit)
        new = replace(target, label=old.label, amount=amount, unit=unit)
        text = f"{words}: {old.label} → {new.product_name}{_new_mark(new)}"
        if (amount, unit) != (old.amount, old.unit):
            text += f", {_amount_text(amount, unit)}"
    lines[line_id] = replace(entry, line=new, name=new.label, changed=True)
    return text


def apply_edits(
    current: list[Line], ops: list[dict], by_id: dict[int, Product],
    by_key: dict[str, Product], legacy_names: dict[int, str], sv: bool,
) -> tuple[LineEdits, list[str]]:
    """The recipe's lines after the operations, in order; errors name the
    operation (1-based). by_id: the recipe's current products; by_key: the
    products the operations name by food key."""
    lines = {ln.id: _current(ln, by_id, legacy_names) for ln in current if ln.id is not None}
    added: list[ProposedLine] = []
    steps: list[str] = []
    errors: list[str] = []
    if not ops:
        errors.append("no edits")
    for i, op in enumerate(ops, 1):
        try:
            steps.append(_apply_op(op, lines, added, by_key, sv))
        except LineError as e:
            errors.append(f"edit {i} ({op.get('op')}): {e}")
    edits = LineEdits(existing=list(lines.values()), added=added, steps=steps)
    if not errors and not added and all(e.removed for e in edits.existing):
        errors.append("a recipe needs at least one line")
    return edits, errors


def edit_product_keys(ops: list[dict]) -> list[str]:
    return product_keys([op for op in ops if op.get("op") in ("swap_product", "add")])


# ----------------------------------------------------------------------------
# Loaders: the plain data above, fetched for a reader. `conn` is a user_tx.
# ----------------------------------------------------------------------------

LINE_COLS = "fdc_id, quantity_g, food_id, amount, unit, label"


def line_from_row(r) -> Line:
    return Line(
        id=r.get("line_id"),
        label=r["label"],
        food_id=r["food_id"],
        amount=float(r["amount"]) if r["amount"] is not None else None,
        unit=r["unit"],
        fdc_id=r["fdc_id"],
        quantity_g=float(r["quantity_g"]) if r["quantity_g"] is not None else None,
    )


def _product_from_row(r) -> Product:
    food = food_from_row(r)
    return Product(id=r["id"], name=food.name, food_group=r["food_group"],
                   units={s.unit: s.grams for s in food.servings}, per100=food.per100,
                   section=r["shop_section"])


async def load_products(conn, food_ids) -> dict[int, Product]:
    ids = sorted({int(i) for i in food_ids if i is not None})
    if not ids:
        return {}
    rows = await conn.fetch(
        f"SELECT id, food_group, shop_section, {_FOOD_COLS} FROM hearth.foods WHERE id = ANY($1::bigint[])", ids,
    )
    return {r["id"]: _product_from_row(r) for r in rows}


async def load_products_by_key(conn, keys) -> dict[str, Product]:
    """Products by the food key the food search hands out (source:source_id)."""
    wanted = sorted({k.partition(":")[::2] for k in keys if k.partition(":")[0] in PRODUCT_KEY_SOURCES})
    if not wanted:
        return {}
    rows = await conn.fetch(
        f"SELECT id, food_group, shop_section, {_FOOD_COLS} FROM hearth.foods "
        "WHERE (source, source_id) IN (SELECT * FROM unnest($1::text[], $2::text[]))",
        [s for s, _ in wanted], [i for _, i in wanted],
    )
    return {f"{r['source']}:{r['source_id']}": _product_from_row(r) for r in rows}
