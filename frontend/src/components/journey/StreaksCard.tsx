import { useTranslation } from "react-i18next";
import type { JourneyMotivation } from "../../api";
import { isoWeek, useFormat } from "../../lib/journeyFormat";
import { Card } from "../ui";

// Three streaks as big numbers with their best, a nudge when today's logging
// would keep the day streak going, and the personal records underneath.
export default function StreaksCard({ m }: { m: JourneyMotivation }) {
  const { t } = useTranslation();
  const f = useFormat();
  const cols = [
    { key: "log", s: m.log_streak, unit: "days" },
    { key: "weigh", s: m.weigh_streak, unit: "weeks" },
    { key: "budget", s: m.budget_streak, unit: "weeks" },
  ] as const;
  return (
    <Card className="col">
      <h3 className="m-0">{t("journey.streaksTitle")}</h3>
      <div className="streaks">
        {cols.map((c) => (
          <div key={c.key} className="streak">
            <span className="streak-n">{c.s.current}</span>
            <span className="streak-unit">{t(`journey.streakUnit.${c.unit}`, { count: c.s.current })}</span>
            <span className="streak-label">{t(`journey.streak.${c.key}`)}</span>
            <span className="streak-best">{t("journey.streakBest", { n: c.s.best })}</span>
          </div>
        ))}
      </div>
      {!m.log_streak.alive && m.log_streak.current > 0 && (
        <p className="streak-nudge m-0">{t("journey.streakNudge", { n: m.log_streak.current + 1 })}</p>
      )}
      <dl className="records">
        {m.lowest && (<><dt>{t("journey.recordLowest")}</dt><dd>{f.kg(m.lowest.kg)} kg · {f.day(m.lowest.day)}</dd></>)}
        {m.best_week_start && m.best_week_kg != null && (
          <><dt>{t("journey.recordBestWeek")}</dt>
            <dd>{f.signed(m.best_week_kg)} kg · {t("journey.week", { n: isoWeek(m.best_week_start) })}</dd></>
        )}
        <dt>{t("journey.recordLongest")}</dt><dd>{m.log_streak.best} {t("journey.streakUnit.days", { count: m.log_streak.best })}</dd>
      </dl>
    </Card>
  );
}
