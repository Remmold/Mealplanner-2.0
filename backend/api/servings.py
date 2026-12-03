"""Household serving units and the food snapshot every logged row carries.

A food's nutrition is per 100 g; a serving says how many grams ONE unit weighs
("st, stor" = 68 g, "dl" = 103 g). Logging stores amount + unit, and grams and
totals are always recomputed here from the snapshot, never taken from a client.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

# unit key -> (Swedish label, English label). Order = display order.
UNITS: dict[str, tuple[str, str]] = {
    "st": ("st", "pc"),
    "st_liten": ("st, liten", "pc, small"),
    "st_stor": ("st, stor", "pc, large"),
    "skiva": ("skiva", "slice"),
    "bit": ("bit", "piece"),
    "portion": ("portion", "serving"),
    "forp": ("förpackning", "package"),
    "glas": ("glas", "glass"),
    "kopp": ("kopp", "cup"),
    "dl": ("dl", "dl"),
    "msk": ("msk", "tbsp"),
    "tsk": ("tsk", "tsp"),
    "ml": ("ml", "ml"),
    "g": ("g", "g"),
}

# Plausible grams for ONE unit. A serving outside its range is dropped: it is
# almost always a unit mix-up (a dl of oil at 900 g, a tsk of salt at 50 g).
BOUNDS: dict[str, tuple[float, float]] = {
    "g": (1, 1),
    "ml": (0.3, 2.0),
    "st": (0.5, 1500),
    "st_liten": (0.5, 800),
    "st_stor": (1, 2000),
    "skiva": (2, 120),
    "bit": (1, 400),
    "portion": (20, 900),
    "forp": (5, 3000),
    "glas": (100, 400),
    "kopp": (50, 350),
    "dl": (15, 200),
    "msk": (2, 30),
    "tsk": (0.5, 12),
}

LIQUID_UNITS = ("ml", "dl", "glas")

# "1 st" of a packaged product means the whole pack only for single servings
# (a candy bar, a 33 cl can); nobody logs a litre of yoghurt as "1 st".
SINGLE_PACK_MAX_G = 500.0


class Per100(BaseModel):
    kcal: float = Field(ge=0)
    protein_g: float = Field(0, ge=0)
    carbs_g: float = Field(0, ge=0)
    fat_g: float = Field(0, ge=0)


class Serving(BaseModel):
    unit: str
    label_sv: str
    label_en: str
    grams: float = Field(gt=0)


class Food(BaseModel):
    """Snapshot of a food at logging time: history never changes when the
    catalogue does. key = 'slv:<nummer>' | 'off:<barcode>' | 'est:<name>'."""

    key: str
    name: str
    name_en: str | None = None
    official_name: str | None = None
    brand: str | None = None
    per100: Per100
    servings: list[Serving]
    default_unit: str = "g"
    estimated: bool = False
    # Renamed or given a unit by the user: their snapshot wins over the catalogue row.
    user_edited: bool = False

    @model_validator(mode="after")
    def _countable_in_st(self) -> Food:
        """People count slices and pieces as "st" ("2 st knäckebröd"), so a food
        that comes in skiva, bit or a single-serving pack always offers st with
        the same weight. Applied here so catalogue rows, logged snapshots and
        AI drafts all get it without rewriting stored data."""
        if any(s.unit == "st" for s in self.servings):
            return self
        by_unit = {s.unit: s.grams for s in self.servings}
        grams = by_unit.get("skiva") or by_unit.get("bit")
        if grams is None and by_unit.get("forp", SINGLE_PACK_MAX_G + 1) <= SINGLE_PACK_MAX_G:
            grams = by_unit["forp"]
        if grams is not None:
            self.servings = [serving("st", grams), *self.servings]
        return self


class Totals(BaseModel):
    kcal: float = 0
    protein_g: float = 0
    carbs_g: float = 0
    fat_g: float = 0


def serving(unit: str, grams: float) -> Serving:
    sv, en = UNITS[unit]
    return Serving(unit=unit, label_sv=sv, label_en=en, grams=round(float(grams), 2))


def valid_serving(unit: str, grams: float | None) -> bool:
    if unit not in BOUNDS or grams is None:
        return False
    lo, hi = BOUNDS[unit]
    return lo <= grams <= hi


def normalize_servings(raw: list[tuple[str, float]], *, liquid: bool = False) -> list[Serving]:
    """Validated, de-duplicated servings in display order, always ending in g.
    Liquids also get ml (density from their dl, else water)."""
    best: dict[str, float] = {}
    for unit, grams in raw:
        if unit == "g" or unit in best or not valid_serving(unit, grams):
            continue
        best[unit] = grams
    if liquid:
        density = best["dl"] / 100 if "dl" in best else 1.0
        if valid_serving("ml", density):
            best.setdefault("ml", density)
            best.setdefault("dl", round(density * 100, 1))
            best.setdefault("glas", round(density * 200, 1))
    best["g"] = 1.0
    return [serving(u, best[u]) for u in UNITS if u in best]


def pick_default_unit(servings: list[Serving], preferred: str | None = None) -> str:
    units = [s.unit for s in servings]
    if preferred in units:
        return preferred  # type: ignore[return-value]
    for u in ("st", "skiva", "portion", "glas", "forp", "dl"):
        if u in units:
            return u
    return "g"


def grams_for(food: Food, amount: float, unit: str) -> float:
    for s in food.servings:
        if s.unit == unit:
            return round(amount * s.grams, 1)
    raise ValueError(f"'{unit}' is not a serving of {food.name}")


def totals_for(food: Food, grams: float) -> Totals:
    f = grams / 100
    p = food.per100
    return Totals(
        kcal=round(p.kcal * f, 1),
        protein_g=round(p.protein_g * f, 1),
        carbs_g=round(p.carbs_g * f, 1),
        fat_g=round(p.fat_g * f, 1),
    )


def sum_totals(parts: list[Totals]) -> Totals:
    return Totals(
        kcal=round(sum(t.kcal for t in parts), 1),
        protein_g=round(sum(t.protein_g for t in parts), 1),
        carbs_g=round(sum(t.carbs_g for t in parts), 1),
        fat_g=round(sum(t.fat_g for t in parts), 1),
    )


def edited_food(food: Food, *, name: str | None = None, unit: str | None = None,
                grams: float | None = None) -> Food:
    """The food renamed and/or with one household unit added or re-weighed (e.g.
    skiva = 35 g for a bread the AI only knew in grams). The new unit becomes the
    default. Raises ValueError for a unit outside UNITS or an implausible weight."""
    data = food.model_dump()
    if name is not None and name.strip():
        data["name"] = name.strip()
    if unit is not None:
        if unit in ("g", "ml") or not valid_serving(unit, grams):
            raise ValueError(f"{grams} g per {unit} isn't a plausible weight")
        # st is derived from skiva/bit (Food._countable_in_st): drop it so it follows.
        keep = [(s.unit, s.grams) for s in food.servings
                if s.unit != unit and not (unit in ("skiva", "bit") and s.unit == "st")]
        liquid = any(s.unit == "ml" for s in food.servings)
        data["servings"] = [s.model_dump() for s in normalize_servings([(unit, grams), *keep], liquid=liquid)]
        data["default_unit"] = unit
    data["user_edited"] = True
    return Food(**data)


def as_whole_units(grams: float, unit_grams: float) -> float | None:
    """grams expressed in the unit when that's a whole or half number (175 g of
    35 g slices = 5), else None so the entry keeps its grams."""
    n = grams / unit_grams
    half = round(n * 2) / 2
    return half if half > 0 and abs(n - half) <= 0.03 * n else None
