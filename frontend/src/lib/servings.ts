import type { Food, Serving, Totals } from "../api";

// Mirrors backend api/servings.py for live previews; the server recomputes
// grams and totals from the same snapshot when an entry is saved.

const isSv = (lang: string) => lang.startsWith("sv");

export function foodName(food: Food, lang: string): string {
  return (!isSv(lang) && food.name_en) || food.name;
}

export function unitLabel(s: Serving, lang: string): string {
  return isSv(lang) ? s.label_sv : s.label_en;
}

export function servingOf(food: Food, unit: string): Serving | undefined {
  return food.servings.find((s) => s.unit === unit);
}

export function gramsFor(food: Food, amount: number, unit: string): number {
  return Math.round(amount * (servingOf(food, unit)?.grams ?? 1) * 10) / 10;
}

export function totalsFor(food: Food, grams: number): Totals {
  const f = grams / 100;
  return {
    kcal: food.per100.kcal * f,
    protein_g: food.per100.protein_g * f,
    carbs_g: food.per100.carbs_g * f,
    fat_g: food.per100.fat_g * f,
  };
}

export function sumTotals(parts: Totals[]): Totals {
  return parts.reduce(
    (a, t) => ({
      kcal: a.kcal + t.kcal,
      protein_g: a.protein_g + t.protein_g,
      carbs_g: a.carbs_g + t.carbs_g,
      fat_g: a.fat_g + t.fat_g,
    }),
    { kcal: 0, protein_g: 0, carbs_g: 0, fat_g: 0 },
  );
}

export function formatNumber(n: number, lang: string): string {
  return n.toLocaleString(isSv(lang) ? "sv-SE" : "en-GB", { maximumFractionDigits: 1 });
}

// "2 st", "1,5 dl", "150 g" — plus "(120 g)" for household units when asked.
export function formatPortion(
  food: Food, amount: number, unit: string, lang: string, withGrams = false,
): string {
  const s = servingOf(food, unit);
  const label = s ? unitLabel(s, lang) : unit;
  const base = `${formatNumber(amount, lang)} ${label}`;
  if (!withGrams || unit === "g") return base;
  return `${base} (${formatNumber(gramsFor(food, amount, unit), lang)} g)`;
}

export function unitOptions(food: Food, lang: string): { value: string; label: string }[] {
  return food.servings.map((s) => ({
    value: s.unit,
    label: s.unit === "g" ? unitLabel(s, lang) : `${unitLabel(s, lang)} (${formatNumber(s.grams, lang)} g)`,
  }));
}

// Grams and ml step in 10s; household units in halves.
export function stepFor(unit: string): number {
  return unit === "g" || unit === "ml" ? 10 : 0.5;
}

// Switching unit keeps the weight roughly the same instead of jumping from
// "2 st" to "2 g".
export function convertAmount(food: Food, amount: number, from: string, to: string): number {
  const grams = gramsFor(food, amount, from);
  const per = servingOf(food, to)?.grams ?? 1;
  const raw = grams / per;
  const precision = to === "g" || to === "ml" ? 1 : 0.5;
  return Math.max(precision, Math.round(raw / precision) * precision);
}
