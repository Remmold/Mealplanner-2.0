import type { DayPace, MealSlot } from "../api";

// Mirrors backend api/day_pace.py (tests/test_day_pace.py pins the maths) so the
// pace line moves every minute without asking the server.

const toMin = (hhmm: string) => {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
};

function ramp(t: number, start: number, end: number): number {
  if (t <= start) return 0;
  if (t >= end) return 1;
  return (t - start) / (end - start);
}

export function dayFraction(now: Date, pace: DayPace): number {
  return ramp(now.getHours() * 60 + now.getMinutes(), toMin(pace.day_start), toMin(pace.day_end));
}

export function expectedKcal(now: Date, pace: DayPace, budgets: Record<MealSlot, number>): number {
  const t = now.getHours() * 60 + now.getMinutes();
  let total = 0;
  for (const meal of ["breakfast", "lunch", "dinner"] as const) {
    total += (budgets[meal] ?? 0) * ramp(t, toMin(pace[`${meal}_start`]), toMin(pace[`${meal}_end`]));
  }
  total += (budgets.snack ?? 0) * ramp(t, toMin(pace.day_start), toMin(pace.day_end));
  return Math.round(total);
}

export function paceValid(p: DayPace): boolean {
  const pairs: [string, string][] = [
    [p.day_start, p.day_end], [p.breakfast_start, p.breakfast_end],
    [p.lunch_start, p.lunch_end], [p.dinner_start, p.dinner_end],
  ];
  return pairs.every(([a, b]) => /^\d\d:\d\d$/.test(a) && /^\d\d:\d\d$/.test(b) && toMin(a) < toMin(b));
}

// Mirrors snack_budget: snacks are the day's buffer. A meal's excess comes off at
// once; a meal's leftover is added once its window has ended. Never below 0.
export function snackBudget(now: Date, pace: DayPace, budgets: Record<MealSlot, number>,
  eaten: Partial<Record<MealSlot, number>>): number {
  const t = now.getHours() * 60 + now.getMinutes();
  let total = budgets.snack ?? 0;
  for (const meal of ["breakfast", "lunch", "dinner"] as const) {
    const left = (budgets[meal] ?? 0) - (eaten[meal] ?? 0);
    if (left < 0 || t >= toMin(pace[`${meal}_end`])) total += left;
  }
  return Math.max(0, Math.round(total));
}
