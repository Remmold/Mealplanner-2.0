import { useTranslation } from "react-i18next";
import type { JourneyPostcard, JourneyStamp } from "../../api";
import { isoWeek, useFormat } from "../../lib/journeyFormat";
import { Card } from "../ui";
import { stampTitle } from "./StampPass";

// Last week in a few plain sentences. Only lines with data show.
export default function PostcardCard({ card, stamps }: { card: JourneyPostcard; stamps: JourneyStamp[] }) {
  const { t } = useTranslation();
  const f = useFormat();
  const week = isoWeek(card.week_start);
  const moved = card.goal_date && card.goal_date_week_before
    ? Math.round((new Date(card.goal_date_week_before).getTime() - new Date(card.goal_date).getTime()) / (7 * 86_400_000))
    : null;
  const earned = stamps.filter((s) => card.stamps.includes(s.id));
  const lines: string[] = [];
  if (card.trend_change_kg != null) {
    lines.push(t("journey.pcTrend", { change: f.signed(card.trend_change_kg), total: f.kg(card.lost_total_kg ?? 0) }));
  }
  lines.push(t("journey.pcLogged", { n: card.logged_days, on: card.on_target_days }));
  if (card.balance != null) {
    lines.push(card.balance >= 0
      ? t("journey.pcUnder", { kcal: f.kcal(card.balance) })
      : t("journey.pcOver", { kcal: f.kcal(-card.balance) }));
  }
  if (card.best_day) lines.push(t("journey.pcBestDay", { day: f.weekday(card.best_day) }));
  if (card.goal_date) {
    lines.push(moved == null || moved === 0
      ? t("journey.pcGoalSame", { date: f.month(card.goal_date) })
      : moved > 0
        ? t("journey.pcGoalCloser", { count: moved, date: f.month(card.goal_date) })
        : t("journey.pcGoalLater", { count: -moved, date: f.month(card.goal_date) }));
  }
  if (earned.length) lines.push(t("journey.pcStamps", { list: earned.map((s) => stampTitle(s, t)).join(", ") }));

  return (
    <Card className="col week-card" aria-label={t("journey.pcAria", { n: week })}>
      <div className="row between baseline wrap">
        <h3 className="m-0">{t("journey.weekTitle", { n: week })}</h3>
        <span className="muted text-small">{f.day(card.week_start)}–{f.day(card.week_end)}</span>
      </div>
      <ul className="week-lines">{lines.map((l) => <li key={l}>{l}</li>)}</ul>
    </Card>
  );
}
