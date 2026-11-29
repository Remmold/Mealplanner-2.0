"""AI food logging: free text and/or photos -> an itemised, nutrition-grounded draft.

Claude itemises the meal (name + grams), maps each item to a nutrition-DB row
via the shared ingredient search, AND gives its own per-100 g estimate. The DB
value wins when it agrees with the estimate; when they disagree wildly (the
search matched the wrong food — e.g. "butter, whipped" vs "peanut butter") or
there is no DB row (composite dishes like lasagne), the estimate is used and the
item is flagged `estimated` so the UI can show it.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, BinaryContent
from pydantic_ai.models.anthropic import AnthropicModelSettings

from api.llm import MODEL, structured
from api.recipe_gen import _do_search, _fetch_nutri, _prep_image, _run_with_retry

Slot = Literal["breakfast", "lunch", "dinner", "snack"]

# DB value must be within this factor of Claude's estimate to be trusted.
_AGREE_FACTOR = 1.6
# Below this many kcal/100 g both sides are "basically nothing" (black coffee,
# water, leafy greens) and ratio comparisons are meaningless.
_LOW_KCAL = 40.0


class ParsedItem(BaseModel):
    name: str
    grams: float = Field(gt=0)
    fdc_id: int | None = None
    est_kcal_per_100g: float = Field(ge=0)
    est_protein_per_100g: float = Field(ge=0)
    est_carbs_per_100g: float = Field(ge=0)
    est_fat_per_100g: float = Field(ge=0)


class ParsedMeal(BaseModel):
    title: str
    slot: Slot | None = None
    items: list[ParsedItem]


class Per100(BaseModel):
    kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float


class DraftItem(BaseModel):
    name: str
    grams: float
    fdc_id: int | None
    per100: Per100
    estimated: bool


class FoodDraft(BaseModel):
    title: str
    slot: Slot
    items: list[DraftItem]


def _agrees(db_kcal: float, est_kcal: float) -> bool:
    if db_kcal < _LOW_KCAL and est_kcal < _LOW_KCAL:
        return True
    lo, hi = sorted((db_kcal, est_kcal))
    return lo > 0 and hi / lo <= _AGREE_FACTOR


def ground_items(items: list[ParsedItem], db: dict[int, dict]) -> list[DraftItem]:
    out: list[DraftItem] = []
    for it in items:
        row = db.get(it.fdc_id) if it.fdc_id is not None else None
        if row and row.get("kcal") is not None and _agrees(row["kcal"], it.est_kcal_per_100g):
            per100 = Per100(
                kcal=row["kcal"],
                protein_g=row.get("protein") or 0.0,
                carbs_g=row.get("carbs") or 0.0,
                fat_g=row.get("fat") or 0.0,
            )
            out.append(DraftItem(name=it.name, grams=it.grams, fdc_id=it.fdc_id,
                                 per100=per100, estimated=False))
        else:
            per100 = Per100(
                kcal=it.est_kcal_per_100g,
                protein_g=it.est_protein_per_100g,
                carbs_g=it.est_carbs_per_100g,
                fat_g=it.est_fat_per_100g,
            )
            out.append(DraftItem(name=it.name, grams=it.grams, fdc_id=None,
                                 per100=per100, estimated=True))
    return out


_SYSTEM = (
    "You are the food-logging assistant in a calorie-tracking app. The user tells "
    "you (in text and/or photos) what they ate; you itemise it so calories can be "
    "counted.\n"
    "- Split the meal into its components, one item per food, each with a realistic "
    "weight in GRAMS for what was actually eaten. Use the stated amounts; convert "
    "pieces/slices/cups/dl/tbsp sensibly; for photos judge portion size from the "
    "plate, cutlery and packaging. If an amount is unstated, assume a typical "
    "single adult portion.\n"
    "- Include what is easy to forget: cooking oil or butter, dressings, sauces, "
    "milk in coffee, sugar.\n"
    "- For each basic food, call search_ingredients with the core ENGLISH word "
    "(e.g. 'egg', 'rye bread', 'butter') and set fdc_id to the best matching row. "
    "Never invent an fdc_id; leave it null if nothing fits.\n"
    "- Composite or restaurant dishes (lasagne, kebab pizza, a burger meal, a "
    "branded snack) usually have no good row: either split them into ingredients, "
    "or keep them as one item with fdc_id null.\n"
    "- ALWAYS give your own best estimate per 100 g (kcal, protein, carbs, fat) for "
    "every item, even when you found an fdc_id — it is used to sanity-check the "
    "match.\n"
    "- title: a short human name for the whole meal, in the user's language.\n"
    "- slot: only set it if the user says which meal it was (breakfast/frukost, "
    "lunch, dinner/middag, snack/mellanmål); otherwise null.\n"
    "- Item names are in the user's language. If the input is not food, return no items."
)

_agent = Agent(
    MODEL,
    output_type=structured(ParsedMeal),
    system_prompt=_SYSTEM,
    model_settings=AnthropicModelSettings(
        max_tokens=16000, extra_body={"output_config": {"effort": "low"}}
    ),
)


@_agent.tool_plain
async def search_ingredients(query: str) -> str:
    """Search the nutrition database by food name; returns fdc_id, name, category
    and kcal/protein/carbs/fat per 100 g."""
    return await _do_search(query)


async def parse_food(
    text: str, images: list[bytes], *, default_slot: Slot, locale: str = "en"
) -> FoodDraft:
    lang = "Swedish" if str(locale).startswith("sv") else "English"
    prompt = text.strip() or "Log what is in the photo(s)."
    parts: list = [f"{prompt}\n\n(Write names in {lang}.)"]
    for raw in images:
        parts.append(BinaryContent(data=_prep_image(raw), media_type="image/jpeg"))
    result = await _run_with_retry(_agent, parts)
    meal: ParsedMeal = result.output

    ids = [i.fdc_id for i in meal.items if i.fdc_id is not None]
    db = await _fetch_nutri(ids)
    return FoodDraft(
        title=meal.title,
        slot=meal.slot or default_slot,
        items=ground_items(meal.items, db),
    )
