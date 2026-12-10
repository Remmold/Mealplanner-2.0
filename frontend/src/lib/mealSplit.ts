import type { MealSlot, MealSplit } from "../api";

const SLOTS: MealSlot[] = ["breakfast", "lunch", "dinner", "snack"];

// Mirrors backend nutrition_targets.meal_targets: the rounding error goes to the
// biggest meal, so the budgets add up to the target and a 0 % meal stays at 0.
export function splitKcal(kcal: number, split: MealSplit): MealSplit {
  const out = { ...split };
  for (const s of SLOTS) out[s] = Math.round((kcal * split[s]) / 100);
  const biggest = SLOTS.reduce((a, b) => (split[b] > split[a] ? b : a));
  out[biggest] += kcal - SLOTS.reduce((sum, s) => sum + out[s], 0);
  return out;
}

// Sets one meal's share and spreads the difference over the others in
// proportion to their current shares, so the total stays 100 and a meal at 0
// stays at 0. If every other meal is at 0 the rest is shared evenly.
export function rebalance(split: MealSplit, slot: MealSlot, value: number): MealSplit {
  const v = Math.max(0, Math.min(100, Math.round(value)));
  const others = SLOTS.filter((s) => s !== slot);
  const rest = 100 - v;
  const current = others.reduce((sum, s) => sum + split[s], 0);
  const raw = others.map((s) => (current > 0 ? (split[s] * rest) / current : rest / others.length));
  const out = { ...split, [slot]: v };
  others.forEach((s, i) => { out[s] = Math.floor(raw[i]); });
  let left = rest - others.reduce((sum, s) => sum + out[s], 0);
  const byFraction = others.map((s, i) => ({ s, f: raw[i] - Math.floor(raw[i]) })).sort((a, b) => b.f - a.f);
  for (const { s } of byFraction) {
    if (left <= 0) break;
    out[s] += 1;
    left -= 1;
  }
  return out;
}

export const sameSplit = (a: MealSplit, b: MealSplit) => SLOTS.every((s) => a[s] === b[s]);
