import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { DayPace, MealSlot } from "../api";
import { dayFraction, expectedKcal } from "../lib/dayPace";

export interface PaceNow {
  now: Date;
  fraction: number;
  expected: number;
}

// The pace "now", shared by the ring's tick and the pace block. Ticks every minute
// and again when the app comes back to the foreground (a home-screen app resumes
// with stale timers). Null when pace is off or there are no meal budgets.
export function useDayPace(
  pace: DayPace | null | undefined,
  budgets: Record<MealSlot, number> | null | undefined,
): PaceNow | null {
  const [now, setNow] = useState(() => new Date());
  const active = !!pace?.enabled && !!budgets;
  useEffect(() => {
    if (!active) return;
    const tick = () => setNow(new Date());
    tick();
    const id = window.setInterval(tick, 60_000);
    const onVisible = () => { if (document.visibilityState === "visible") tick(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [active]);
  if (!active) return null;
  return { now, fraction: dayFraction(now, pace!), expected: expectedKcal(now, pace!, budgets!) };
}

// The verdict first, in ink, so it reads at a glance; the clock and the "by now"
// number as small print. Neutral on purpose: under pace at 15:00 isn't a fault,
// so no red/green. The key glyph matches the tick on the calorie ring.
export default function DayPaceLine({ pace, eaten }: { pace: PaceNow; eaten: number }) {
  const { t, i18n } = useTranslation();
  const n = (v: number) => Math.round(v).toLocaleString(i18n.language);
  const diff = Math.round(eaten) - pace.expected;
  const pct = Math.round(pace.fraction * 100);
  const clock = pace.now.toLocaleTimeString(i18n.language, { hour: "2-digit", minute: "2-digit" });

  return (
    <div className="pace">
      <strong className="pace-verdict">
        {Math.abs(diff) < 50 ? t("today.paceOn")
          : diff > 0 ? t("today.paceOver", { kcal: n(diff) })
            : t("today.paceUnder", { kcal: n(-diff) })}
      </strong>
      <div className="pace-bar-row">
        <div className="pace-track" role="progressbar" aria-valuemin={0} aria-valuemax={100}
          aria-valuenow={pct} aria-label={t("today.paceAria")}>
          <div className="pace-fill" style={{ width: `${pace.fraction * 100}%` }} />
        </div>
        <span className="pace-pct">{t("today.paceDayPct", { pct })}</span>
      </div>
      <p className="pace-note">
        <span className="pace-key" aria-hidden />
        {t("today.paceNote", { expected: n(pace.expected), time: clock })}
      </p>
    </div>
  );
}
