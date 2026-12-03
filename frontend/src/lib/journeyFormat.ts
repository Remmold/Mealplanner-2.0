import { useTranslation } from "react-i18next";

// Dates, kg and kcal the way the journey shows them, in the user's language.
export function useFormat() {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  const day = (iso: string) =>
    new Date(`${iso}T12:00:00`).toLocaleDateString(lang, { day: "numeric", month: "short" });
  const weekday = (iso: string) =>
    new Date(`${iso}T12:00:00`).toLocaleDateString(lang, { weekday: "long", day: "numeric", month: "short" });
  const month = (iso: string) =>
    new Date(`${iso}T12:00:00`).toLocaleDateString(lang, { month: "short", year: "numeric" });
  const kg = (v: number) => v.toLocaleString(lang, { maximumFractionDigits: 1 });
  const kcal = (v: number) => Math.round(v).toLocaleString(lang);
  const signed = (v: number) => (v > 0 ? "+" : "") + v.toLocaleString(lang, { maximumFractionDigits: 1 });
  return { lang, day, weekday, month, kg, kcal, signed };
}

// ISO week number (Monday weeks, week 1 holds the year's first Thursday).
export function isoWeek(iso: string): number {
  const d = new Date(`${iso}T12:00:00`);
  const thu = new Date(d);
  thu.setDate(d.getDate() - ((d.getDay() + 6) % 7) + 3);
  const jan4 = new Date(thu.getFullYear(), 0, 4);
  return 1 + Math.round(((thu.getTime() - jan4.getTime()) / 86_400_000 - 3 + ((jan4.getDay() + 6) % 7)) / 7);
}
