"""Daily calorie + macro targets from a body profile (pure functions, no I/O).

BMR is Mifflin-St Jeor; TDEE = BMR × activity factor; the target subtracts the
deficit implied by the chosen weekly loss (≈7700 kcal per kg of body fat),
floored so an aggressive goal can't produce a crash diet. Protein is set per kg
of body weight (protects muscle in a deficit) — of the goal weight when that is
lower, since per-kg protein on a high current weight gives unrealistic targets
(272 g/day at 170 kg). Fat is a fixed share of energy, carbs take the remainder.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Sex = Literal["male", "female"]
Activity = Literal["sedentary", "light", "moderate", "active", "very_active"]

ACTIVITY_FACTOR: dict[str, float] = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
    "very_active": 1.9,
}

KCAL_PER_KG_FAT = 7700.0
KCAL_FLOOR: dict[str, int] = {"male": 1500, "female": 1200}
PROTEIN_G_PER_KG = 1.6
FAT_SHARE = 0.30


@dataclass(frozen=True)
class Targets:
    kcal: int
    protein_g: int
    carbs_g: int
    fat_g: int
    bmr: int
    tdee: int
    floored: bool


def planning_weight(weights: list[float]) -> float | None:
    """Weight the targets are built on, from the last 14 days of weigh-ins (oldest first).

    The lowest mean of 3 consecutive weigh-ins: biased low so day-to-day water
    swings never inflate the targets, but one odd reading can't set the value alone.
    Under 3 weigh-ins, their plain mean.
    """
    if not weights:
        return None
    if len(weights) < 3:
        return sum(weights) / len(weights)
    return min(sum(weights[i : i + 3]) / 3 for i in range(len(weights) - 2))


def bmr_mifflin(sex: Sex, weight_kg: float, height_cm: float, age: int) -> float:
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    return base + 5 if sex == "male" else base - 161


def compute_targets(
    *,
    sex: Sex,
    weight_kg: float,
    height_cm: float,
    age: int,
    activity: Activity,
    weekly_loss_kg: float,
    kcal_override: int | None = None,
    goal_weight_kg: float | None = None,
    tdee_adjust: int = 0,
) -> Targets:
    """tdee_adjust: kcal/day the user's own data says the formula is off by
    (accepted from a weekly check-in, see api.journey)."""
    bmr = bmr_mifflin(sex, weight_kg, height_cm, age)
    tdee = bmr * ACTIVITY_FACTOR[activity] + tdee_adjust
    if kcal_override:
        kcal = float(kcal_override)
        floored = False
    else:
        raw = tdee - weekly_loss_kg * KCAL_PER_KG_FAT / 7
        kcal = max(raw, KCAL_FLOOR[sex])
        floored = raw < KCAL_FLOOR[sex]

    protein_basis = min(weight_kg, goal_weight_kg) if goal_weight_kg else weight_kg
    protein_g = PROTEIN_G_PER_KG * protein_basis
    fat_g = kcal * FAT_SHARE / 9
    carbs_g = max(0.0, (kcal - protein_g * 4 - fat_g * 9) / 4)
    return Targets(
        kcal=round(kcal),
        protein_g=round(protein_g),
        carbs_g=round(carbs_g),
        fat_g=round(fat_g),
        bmr=round(bmr),
        tdee=round(tdee),
        floored=floored,
    )


# Default share of the day per meal, in percent; a user's own split replaces it.
MEAL_SPLIT: dict[str, int] = {"breakfast": 25, "lunch": 30, "dinner": 35, "snack": 10}


def meal_targets(kcal: int, split: dict[str, int] | None = None) -> dict[str, int]:
    """Daily kcal split across meals (Lifesum-style budgets). Rounding error goes
    to the biggest meal so the budgets always add up to the daily target exactly
    and a meal set to 0 % stays at 0."""
    split = split or MEAL_SPLIT
    out = {slot: round(kcal * split[slot] / 100) for slot in MEAL_SPLIT}
    out[max(MEAL_SPLIT, key=lambda s: split[s])] += kcal - sum(out.values())
    return out


def weeks_to_goal(weight_kg: float, goal_kg: float | None, weekly_loss_kg: float) -> float | None:
    if goal_kg is None or weekly_loss_kg <= 0 or weight_kg <= goal_kg:
        return None
    return (weight_kg - goal_kg) / weekly_loss_kg
