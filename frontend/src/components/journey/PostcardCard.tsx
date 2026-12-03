import { useTranslation } from "react-i18next";
import type { JourneyPostcard, JourneyStamp } from "../../api";
import { isoWeek, useFormat } from "../../lib/journeyFormat";
import { stampTitle } from "./StampPass";

// Last week as a postcard: the message on the left, a perforated postage stamp
// with the week number and a postmark on the right. Only lines with data show.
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
    <article className="postcard" aria-label={t("journey.pcAria", { n: week })}>
      <div className="postcard-msg">
        <p className="postcard-hello">{t("journey.pcHello", { n: week })}</p>
        <ul>{lines.map((l) => <li key={l}>{l}</li>)}</ul>
        <p className="postcard-sign">{t("journey.pcSign")}</p>
      </div>
      <div className="postcard-side" aria-hidden>
        <div className="postage">
          <span className="postage-label">{t("journey.pcWeekShort")}</span>
          <span className="postage-n">{week}</span>
          <span className="postage-label">{f.day(card.week_start)}–{f.day(card.week_end)}</span>
        </div>
        <svg className="postmark" viewBox="0 0 120 40">
          {[8, 16, 24, 32].map((y) => (
            <path key={y} d={`M2 ${y} q 9 -5 18 0 t 18 0 t 18 0 t 18 0 t 18 0 t 18 0`} />
          ))}
        </svg>
      </div>
    </article>
  );
}
