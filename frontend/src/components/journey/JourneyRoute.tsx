import { useTranslation } from "react-i18next";
import type { Journey } from "../../api";
import { comparison } from "../../lib/comparisons";
import { useFormat } from "../../lib/journeyFormat";
import { useMeasuredWidth } from "../../lib/useMeasuredWidth";
import { Card } from "../ui";

// The journey as a train line: start on the left, goal on the right, every
// milestone a station (filled once the trend has passed it) and a pin where the
// trend is now. Station labels are skipped where they'd collide.
export default function JourneyRoute({ journey }: { journey: Journey }) {
  const { t } = useTranslation();
  const f = useFormat();
  const [ref, width] = useMeasuredWidth<HTMLDivElement>(600, 260);
  const start = journey.start!.kg;
  const goal = journey.goal_kg;
  const now = journey.trend_now_kg ?? start;
  const lost = Math.max(0, start - now);
  const cmp = comparison(lost, f.lang);
  if (goal == null || goal >= start) {
    return cmp.now ? <Card><p className="m-0">{t("journey.weightOf", { thing: cmp.now.name })}</p></Card> : null;
  }

  const pad = 22;
  const span = width - pad * 2;
  const x = (kg: number) => pad + span * Math.min(1, Math.max(0, (start - kg) / (start - goal)));
  const y = 44;
  const xNow = x(now);
  const stations = journey.milestones.map((m) => ({ kg: m.kg, reached: m.reached_on != null, goal: m.kg === goal }));
  const next = stations.find((s) => !s.reached);
  const pct = Math.round((journey.motivation?.progress ?? (start - now) / (start - goal)) * 100);

  let lastLabel = x(start);
  const labels = stations.map((s) => {
    const sx = x(s.kg);
    const show = s.goal || (sx - lastLabel >= 30 && x(goal) - sx >= 30);
    if (show) lastLabel = sx;
    return show;
  });

  return (
    <Card className="col route-card">
      <div className="row between baseline wrap">
        <h3 className="m-0">{t("journey.routeTitle")}</h3>
        <span className="route-pct">{t("journey.routePct", { pct })}</span>
      </div>
      <div ref={ref}>
        <svg width={width} height={84} role="img"
          aria-label={t("journey.routeAria", { start: f.kg(start), now: f.kg(now), goal: f.kg(goal), pct })}>
          <line x1={pad} x2={width - pad} y1={y} y2={y} className="route-rail" />
          <line x1={pad} x2={xNow} y1={y} y2={y} className="route-done" />
          <circle cx={pad} cy={y} r={7} className="route-terminus" />
          <text x={pad} y={y + 26} className="route-label" textAnchor="start">{t("journey.routeStart")}</text>
          {stations.map((s, i) => (
            <g key={s.kg}>
              {s.goal
                ? <rect x={x(s.kg) - 7} y={y - 7} width={14} height={14} rx={2}
                    className={s.reached ? "route-terminus" : "route-goal"} />
                : <circle cx={x(s.kg)} cy={y} r={5.5} className={s.reached ? "route-stop-done" : "route-stop"} />}
              {labels[i] && (
                <text x={x(s.kg)} y={y + 26} className={s.goal ? "route-label route-label-goal" : "route-label"}
                  textAnchor={s.goal ? "end" : "middle"} dx={s.goal ? 8 : 0}>
                  {s.goal ? `${t("journey.routeGoal")} ${f.kg(s.kg)}` : f.kg(s.kg)}
                </text>
              )}
            </g>
          ))}
          <g transform={`translate(${xNow} ${y})`} className="route-pin">
            <path d="M0 -3 L-6 -15 A7 7 0 1 1 6 -15 Z" />
            <circle cx={0} cy={-18} r={2.4} className="route-pin-dot" />
          </g>
          <text x={Math.min(Math.max(xNow, pad + 30), width - pad - 30)} y={12} className="route-now" textAnchor="middle">
            {t("journey.routeHere", { kg: f.kg(now) })}
          </text>
        </svg>
      </div>
      {next && (
        <p className="m-0">{t("journey.routeNext", { kg: f.kg(Math.max(0, now - next.kg)), station: f.kg(next.kg) })}</p>
      )}
      <p className="muted m-0">
        {cmp.now ? t("journey.weightOf", { thing: cmp.now.name }) : t("journey.weightOfNone")}
        {cmp.next && <> {t("journey.weightNext", { thing: cmp.next.name, kg: f.kg(cmp.next.kg - lost) })}</>}
      </p>
    </Card>
  );
}
