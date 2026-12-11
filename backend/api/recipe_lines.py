"""Recipe lines: the one place that reads them (ADR 0001).

A recipe line is either a product line (a product from hearth.foods, an amount
in one of its units, and the recipe's own wording) or a legacy line (a USDA
food and grams). Everything here is pure: plain data in, lines out. The
loaders at the bottom fetch that plain data for the readers.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from api.models import ShoppingListItem

# Shopping list display unit, in order of preference, with its list label.
SHOPPING_UNITS: tuple[tuple[str, str], ...] = (("forp", "förp"), ("st", "st"))
OTHER_CATEGORY = "Övrigt"
GRAMS_STEP = 10


@dataclass(frozen=True)
class Product:
    id: int
    name: str
    food_group: str | None
    units: dict[str, float]  # unit code -> grams of one


@dataclass(frozen=True)
class Line:
    label: str | None = None
    food_id: int | None = None
    amount: float | None = None
    unit: str | None = None
    fdc_id: int | None = None
    quantity_g: float | None = None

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
        category = (product.food_group if product else None) or OTHER_CATEGORY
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
                food_id=line.food_id, fdc_id=None,
            ))
        else:
            views.append(LineView(
                label=line.label, name=legacy_names.get(line.fdc_id) if line.fdc_id is not None else None,
                amount=None, unit=None,
                grams=line.quantity_g, food_id=None, fdc_id=line.fdc_id,
            ))
    return views


# ----------------------------------------------------------------------------
# Loaders: the plain data above, fetched for a reader. `conn` is a user_tx.
# ----------------------------------------------------------------------------

LINE_COLS = "fdc_id, quantity_g, food_id, amount, unit, label"


def line_from_row(r) -> Line:
    return Line(
        label=r["label"],
        food_id=r["food_id"],
        amount=float(r["amount"]) if r["amount"] is not None else None,
        unit=r["unit"],
        fdc_id=r["fdc_id"],
        quantity_g=float(r["quantity_g"]) if r["quantity_g"] is not None else None,
    )


async def load_products(conn, food_ids) -> dict[int, Product]:
    from api.food_catalog import _FOOD_COLS, food_from_row

    ids = sorted({int(i) for i in food_ids if i is not None})
    if not ids:
        return {}
    rows = await conn.fetch(
        f"SELECT id, food_group, {_FOOD_COLS} FROM hearth.foods WHERE id = ANY($1::bigint[])", ids,
    )
    products: dict[int, Product] = {}
    for r in rows:
        food = food_from_row(r)
        products[r["id"]] = Product(
            id=r["id"], name=food.name, food_group=r["food_group"],
            units={s.unit: s.grams for s in food.servings},
        )
    return products
