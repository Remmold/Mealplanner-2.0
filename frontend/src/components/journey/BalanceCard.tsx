import { useTranslation } from "react-i18next";
import type { JourneyBalance } from "../../api";
import { isoWeek, useFormat } from "../../lib/journeyFormat";
import { Card } from "../ui";

const BAR_W = 22;
const BAR_GAP = 8;
const HALF_H = 36;

// Net kcal since the first weigh-in, framed for off days: the days that went
// well stay banked, and an off day only gives back what it cost.
export default function BalanceCard({ b }: { b: JourneyBalance }) {
  const { t } = useTranslation();
  const f = useFormat();
  if (b.logged_days === 0) return null;

  const ahead = b.net >= 0;
  const goodDays = b.logged_days - b.off_days;
  const avgGoodDay = goodDays > 0 ? b.banked / goodDays : 0;
  const recoverDays = !ahead && avgGoodDay > 0 ? Math.ceil(-b.net / avgGoodDay) : null;

  const weeks = b.weeks.slice(-12);
  const peak = Math.max(1, ...weeks.map((w) => Math.abs(w.net)));
  const width = weeks.length * (BAR_W + BAR_GAP);

  return (
    <Card className="col">
      <h3 className="m-0">{t("journey.balanceTitle")}</h3>
      <div className="balance-total">
        <span className={ahead ? "balance-n balance-ahead" : "balance-n balance-behind"}>{f.kcal(Math.abs(b.net))}</span>
        <span className="balance-label">{t(ahead ? "journey.balanceAhead" : "journey.balanceBehind")}</span>
        <span className="balance-kg">{t("journey.balanceKg", { kg: f.kg(Math.abs(b.net_kg)) })}</span>
      </div>
      <p className="m-0">{t("journey.balanceBanked", { banked: f.kcal(b.banked) })}</p>
      {b.off_days > 0 && (
        <p className="balance-note m-0">{t("journey.balanceOff", { count: b.off_days, given: f.kcal(b.given_back) })}</p>
      )}
      {recoverDays != null && (
        <p className="balance-note m-0">{t("journey.balanceRecover", { count: recoverDays })}</p>
      )}
      {weeks.length > 1 && (
        <>
          <span className="balance-label">{t("journey.balanceWeeks")}</span>
          <svg
            className="balance-chart" viewBox={`0 0 ${width} ${HALF_H * 2}`} role="img"
            aria-label={t("journey.balanceChartAria")}
          >
            <line className="balance-axis" x1={0} x2={width} y1={HALF_H} y2={HALF_H} />
            {weeks.map((w, i) => {
              const h = Math.max(1, (Math.abs(w.net) / peak) * HALF_H);
              return (
                <rect
                  key={w.week_start}
                  className={w.net >= 0 ? "balance-bar-ahead" : "balance-bar-behind"}
                  x={i * (BAR_W + BAR_GAP) + BAR_GAP / 2} width={BAR_W}
                  y={w.net >= 0 ? HALF_H - h : HALF_H} height={h} rx={3}
                >
                  <title>{`${t("journey.week", { n: isoWeek(w.week_start) })}: ${f.signed(w.net)} kcal`}</title>
                </rect>
              );
            })}
          </svg>
        </>
      )}
      {b.unlogged_days > 0 && <p className="muted text-small m-0">{t("journey.balanceUnlogged", { n: b.unlogged_days })}</p>}
      <p className="muted text-small m-0">{t("journey.balanceExplain")}</p>
    </Card>
  );
}
