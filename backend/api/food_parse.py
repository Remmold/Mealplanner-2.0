"""AI food logging: free text and/or photos -> an itemised, nutrition-grounded draft.

Claude itemises the meal as amount + household unit ("2 st", "1 skiva",
"1 msk"), matches each item to the food catalogue (Livsmedelsverket + scanned
products), AND gives its own per-100 g estimate. The catalogue value wins when
it agrees with the estimate; when they disagree wildly (the search matched the
wrong food) or there is no match (composite dishes like lasagne), the estimate
is used and the food is flagged `estimated` so the UI can show it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, BinaryContent
from pydantic_ai.models.anthropic import AnthropicModelSettings

from api.llm import MODEL, structured
from api.recipe_gen import _prep_image, _run_with_retry
from api.servings import (
    LIQUID_UNITS, UNITS, Food, Per100, normalize_servings, serving, valid_serving,
)

Slot = Literal["breakfast", "lunch", "dinner", "snack"]
UnitKey = Literal[
    "st", "st_liten", "st_stor", "skiva", "bit", "portion", "forp", "glas", "kopp",
    "dl", "msk", "tsk", "ml", "g",
]

# Catalogue value must be within this factor of Claude's estimate to be trusted.
_AGREE_FACTOR = 1.6
# Below this many kcal/100 g both sides are "basically nothing" (black coffee,
# water, leafy greens) and ratio comparisons are meaningless.
_LOW_KCAL = 40.0


class ParsedItem(BaseModel):
    name: str
    amount: float = Field(gt=0)
    unit: UnitKey
    grams_per_unit: float = Field(gt=0)
    food_id: int | None = None
    est_kcal_per_100g: float = Field(ge=0)
    est_protein_per_100g: float = Field(ge=0)
    est_carbs_per_100g: float = Field(ge=0)
    est_fat_per_100g: float = Field(ge=0)


class ParsedMeal(BaseModel):
    title: str
    slot: Slot | None = None
    items: list[ParsedItem]


class DraftItem(BaseModel):
    food: Food
    amount: float
    unit: str


class FoodDraft(BaseModel):
    title: str
    slot: Slot
    items: list[DraftItem]


def _agrees(db_kcal: float, est_kcal: float) -> bool:
    if db_kcal < _LOW_KCAL and est_kcal < _LOW_KCAL:
        return True
    lo, hi = sorted((db_kcal, est_kcal))
    return lo > 0 and hi / lo <= _AGREE_FACTOR


def _with_unit(food: Food, it: ParsedItem) -> DraftItem:
    """Keep Claude's unit when the food has it (catalogue grams win) or when its
    grams are plausible; otherwise fall back to grams."""
    units = {s.unit for s in food.servings}
    if it.unit in units:
        return DraftItem(food=food, amount=it.amount, unit=it.unit)
    if valid_serving(it.unit, it.grams_per_unit):
        order = list(UNITS)
        added = sorted(food.servings + [serving(it.unit, it.grams_per_unit)],
                       key=lambda s: order.index(s.unit))
        return DraftItem(food=food.model_copy(update={"servings": added}),
                         amount=it.amount, unit=it.unit)
    return DraftItem(food=food, amount=round(it.amount * it.grams_per_unit), unit="g")


def ground_items(items: list[ParsedItem], catalogue: dict[int, Food]) -> list[DraftItem]:
    out: list[DraftItem] = []
    for it in items:
        food = catalogue.get(it.food_id) if it.food_id is not None else None
        if food is not None and _agrees(food.per100.kcal, it.est_kcal_per_100g):
            out.append(_with_unit(food, it))
            continue
        servings = normalize_servings(
            [(it.unit, it.grams_per_unit)], liquid=it.unit in LIQUID_UNITS
        )
        estimated = Food(
            key=f"est:{it.name.strip().lower()}",
            name=it.name.strip(),
            per100=Per100(
                kcal=it.est_kcal_per_100g,
                protein_g=it.est_protein_per_100g,
                carbs_g=it.est_carbs_per_100g,
                fat_g=it.est_fat_per_100g,
            ),
            servings=servings,
            default_unit=it.unit if it.unit in {s.unit for s in servings} else "g",
            estimated=True,
        )
        out.append(_with_unit(estimated, it))
    return out


_UNIT_GUIDE = ", ".join(f"{k} ({sv})" for k, (sv, _en) in UNITS.items())

_SYSTEM = (
    "You are the food-logging assistant in a calorie-tracking app. The user tells "
    "you (in text and/or photos) what they ate; you itemise it so calories can be "
    "counted.\n"
    "- Split the meal into its components, one item per food. Give each item an "
    "amount in a household unit the way a person would say it: 2 st ägg, 1 skiva "
    "bröd, 1 msk smör, 2 dl mjölk, 1 portion lasagne. Use grams only when the user "
    "gave grams or nothing else fits.\n"
    f"- unit must be one of these keys: {_UNIT_GUIDE}.\n"
    "- grams_per_unit = what ONE unit of this food weighs in grams (1 for g). If "
    "the matched food lists that unit, use its grams.\n"
    "- Use the stated amounts; for photos judge portion size from the plate, "
    "cutlery and packaging. If an amount is unstated, assume a typical single "
    "adult portion.\n"
    "- Include what is easy to forget: cooking oil or butter, dressings, sauces, "
    "milk in coffee, sugar.\n"
    "- For each food, call search_foods with a short Swedish word or two (the "
    "catalogue is Swedish; e.g. 'ägg kokt', 'knäckebröd', 'smör') and set food_id "
    "to the best matching row. Prefer plain, everyday forms. Never invent a food_id; "
    "leave it null if nothing fits.\n"
    "- Composite or restaurant dishes (lasagne, kebabpizza, a burger meal, a "
    "branded snack) usually have no good row: keep them as one item with food_id "
    "null and unit portion or st.\n"
    "- ALWAYS give your own best estimate per 100 g (kcal, protein, carbs, fat) for "
    "every item, even when you found a food_id; it is used to sanity-check the "
    "match.\n"
    "- title: a short human name for the whole meal, in the user's language.\n"
    "- slot: only set it if the user says which meal it was (breakfast/frukost, "
    "lunch, dinner/middag, snack/mellanmål); otherwise null.\n"
    "- Item names are in the user's language and name the food only, never an amount "
    "('Pågen limpa', not 'Pågen limpa (5 skivor)'): counts go in amount + unit "
    "(5 skiva, grams_per_unit 35). If the input is not food, return no items."
)

_agent = Agent(
    MODEL,
    output_type=structured(ParsedMeal),
    system_prompt=_SYSTEM,
    model_settings=AnthropicModelSettings(
        max_tokens=16000, extra_body={"output_config": {"effort": "low"}}
    ),
)


def _describe(food_id: int, food: Food) -> str:
    units = ", ".join(f"{s.unit} {s.grams:g} g" for s in food.servings if s.unit != "g")
    p = food.per100
    brand = f" ({food.brand})" if food.brand else ""
    return (
        f"food_id={food_id} | {food.name}{brand} | {p.kcal:g} kcal, {p.protein_g:g} g "
        f"protein, {p.carbs_g:g} g carbs, {p.fat_g:g} g fat per 100 g | "
        f"units: {units or 'g only'}"
    )


@_agent.tool_plain
async def search_foods(query: str) -> str:
    """Search the food catalogue by name (Swedish works best); returns food_id,
    name, nutrition per 100 g and the household units with their grams."""
    from api.db import service_tx
    from api.food_catalog import food_from_row, search_catalogue_rows

    async with service_tx() as conn:
        rows = await search_catalogue_rows(conn, query, limit=12)
    if not rows:
        return f"No foods found for '{query}'. Try a shorter or more general word."
    return "\n".join(_describe(r["id"], food_from_row(r)) for r in rows)


async def parse_food(
    text: str, images: list[bytes], *, default_slot: Slot, locale: str = "en"
) -> FoodDraft:
    from api.db import service_tx
    from api.food_catalog import foods_by_ids

    lang = "Swedish" if str(locale).startswith("sv") else "English"
    prompt = text.strip() or "Log what is in the photo(s)."
    parts: list = [f"{prompt}\n\n(Write names in {lang}.)"]
    for raw in images:
        parts.append(BinaryContent(data=_prep_image(raw), media_type="image/jpeg"))
    result = await _run_with_retry(_agent, parts)
    meal: ParsedMeal = result.output

    ids = [i.food_id for i in meal.items if i.food_id is not None]
    async with service_tx() as conn:
        catalogue = await foods_by_ids(conn, ids)
    return FoodDraft(
        title=meal.title,
        slot=meal.slot or default_slot,
        items=ground_items(meal.items, catalogue),
    )
