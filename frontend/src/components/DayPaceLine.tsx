import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { DayPace, MealSlot } from "../api";
import { dayFraction, expectedKcal } from "../lib/dayPace";

// How much of the day has passed and about how much would be eaten by now on
// the user's meal times. Neutral on purpose: being under at 15:00 isn't a fault,
// so no red/green, just the numbers.
export default function DayPaceLine({
  pace, budgets, eaten,
}: {
  pace: DayPace;
  budgets: Record<MealSlot, number>;
  eaten: number;
}) {
  const { t, i18n } = useTranslation();
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(id);
  }, []);

  const n = (v: number) => Math.round(v).toLocaleString(i18n.language);
  const fraction = dayFraction(now, pace);
  const expected = expectedKcal(now, pace, budgets);
  const diff = Math.round(eaten) - expected;
  const clock = now.toLocaleTimeString(i18n.language, { hour: "2-digit", minute: "2-digit" });

  return (
    <div className="pace">
      <div className="pace-head">
        <span>{t("today.paceTitle", { time: clock, pct: Math.round(fraction * 100) })}</span>
      </div>
      <div className="pace-track" role="progressbar" aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={Math.round(fraction * 100)} aria-label={t("today.paceAria")}>
        <div className="pace-fill" style={{ width: `${fraction * 100}%` }} />
      </div>
      <p className="muted text-small m-0">
        {t("today.paceExpected", { expected: n(expected), eaten: n(eaten) })}
        {" "}
        {Math.abs(diff) < 50 ? t("today.paceOn")
          : diff > 0 ? t("today.paceAhead", { kcal: n(diff) })
            : t("today.paceBehind", { kcal: n(-diff) })}
      </p>
    </div>
  );
}
