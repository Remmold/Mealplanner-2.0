import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { BudgetDay } from "../api";
import { useMeasuredWidth } from "../lib/useMeasuredWidth";

// kcal eaten per day as columns, each with a short line at that day's target
// (the weekly budget's adjusted target when it differs). One series, so no
// colour legend: the caption names the column and the line, and over/under
// reads from where the column ends against its line.

const PL = 40;
const PR = 8;
const PT = 10;
const PB = 22;

function niceStep(span: number): number {
  const pow = 10 ** Math.floor(Math.log10(span / 4 || 1));
  for (const m of [1, 2, 5, 10]) if (span / (m * pow) <= 4) return m * pow;
  return 10 * pow;
}

// A column with 4px rounded top corners, square at the baseline.
function column(x: number, w: number, yTop: number, yBase: number): string {
  const r = Math.min(4, w / 2, Math.max(0, yBase - yTop));
  return `M${x},${yBase}V${yTop + r}Q${x},${yTop} ${x + r},${yTop}H${x + w - r}Q${x + w},${yTop} ${x + w},${yTop + r}V${yBase}Z`;
}

export default function KcalColumns({
  days, today, height = 150, labelEvery = 1,
}: {
  days: BudgetDay[];
  today: string;
  height?: number;
  labelEvery?: number;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [ref, W] = useMeasuredWidth<HTMLDivElement>(640, 240);
  const [active, setActive] = useState<number | null>(null);
  const H = height;

  const goal = (d: BudgetDay) => d.adjusted ?? d.target;
  const top = Math.max(1000, ...days.map((d) => Math.max(d.eaten ?? 0, goal(d) ?? 0)));
  const step = niceStep(top);
  const hi = Math.ceil((top * 1.05) / step) * step;
  const slot = (W - PL - PR) / Math.max(1, days.length);
  const bw = Math.max(3, Math.min(24, slot - 2));
  const x = (i: number) => PL + i * slot + (slot - bw) / 2;
  const y = (v: number) => PT + (1 - v / hi) * (H - PT - PB);
  const ticks: number[] = [];
  for (let v = 0; v <= hi; v += step) ticks.push(v);
  const n = (v: number) => Math.round(v).toLocaleString(lang);
  const dayLabel = (iso: string, long = false) => new Date(`${iso}T12:00:00`).toLocaleDateString(lang,
    long ? { weekday: "short", day: "numeric", month: "short" }
      : labelEvery === 1 ? { weekday: "narrow" } : { day: "numeric", month: "numeric" });

  const a = active != null ? days[active] : null;
  const ag = a ? goal(a) : null;

  return (
    <div className="kcal-columns" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} className="kcal-columns-svg" role="img" aria-label={t("today.weekChartLabel")}
        onPointerLeave={() => setActive(null)}>
        {ticks.map((v) => (
          <g key={v}>
            <line className="chart-grid" x1={PL} x2={W - PR} y1={y(v)} y2={y(v)} />
            <text className="chart-tick" x={PL - 6} y={y(v) + 4} textAnchor="end">{n(v)}</text>
          </g>
        ))}
        {days.map((d, i) => {
          const future = d.day > today;
          const g = goal(d);
          return (
            <g key={d.day} className={d.day === today ? "kcal-col kcal-col-today" : "kcal-col"}>
              {d.eaten != null && d.eaten > 0 && (
                <path className="kcal-bar" d={column(x(i), bw, y(d.eaten), y(0))} />
              )}
              {d.eaten == null && !future && g != null && (
                <line className="kcal-unlogged" x1={x(i)} x2={x(i) + bw} y1={y(0) - 1} y2={y(0) - 1} />
              )}
              {g != null && (
                <line className={future ? "kcal-target kcal-target-future" : "kcal-target"}
                  x1={x(i) - 2} x2={x(i) + bw + 2} y1={y(g)} y2={y(g)} />
              )}
              {i % labelEvery === 0 && (
                <text className={d.day === today ? "chart-tick chart-tick-strong" : "chart-tick"}
                  x={x(i) + bw / 2} y={H - 6} textAnchor="middle">{dayLabel(d.day)}</text>
              )}
              <rect x={PL + i * slot} y={PT} width={slot} height={H - PT - PB} fill="transparent"
                onPointerEnter={() => setActive(i)} onPointerDown={() => setActive(i)} />
            </g>
          );
        })}
      </svg>

      {a && (
        <div className="chart-tooltip journey-tooltip"
          style={{ left: `${((x(active!) + bw / 2) / W) * 100}%` }}>
          <strong>{dayLabel(a.day, true)}</strong>
          <div>{a.eaten != null ? t("today.weekAte", { kcal: n(a.eaten) }) : t("today.weekNotLogged")}</div>
          {ag != null && (
            <div>
              {t("today.weekTarget", { kcal: n(ag) })}
              {a.adjusted != null && a.target != null && a.adjusted !== a.target
                ? ` (${t("today.weekNormally", { kcal: n(a.target) })})` : ""}
            </div>
          )}
          {a.eaten != null && ag != null && (
            <div>{a.eaten > ag
              ? t("today.weekOver", { kcal: n(a.eaten - ag) })
              : t("today.weekUnder", { kcal: n(ag - a.eaten) })}</div>
          )}
        </div>
      )}
      <p className="muted text-small m-0">{t("today.weekChartCaption")}</p>

      <div className="sr-only"><table>
        <caption>{t("today.weekChartLabel")}</caption>
        <tbody>
          {days.map((d) => (
            <tr key={d.day}>
              <td>{d.day}</td>
              <td>{d.eaten != null ? `${n(d.eaten)} kcal` : t("today.weekNotLogged")}</td>
              <td>{goal(d) != null ? `${n(goal(d)!)} kcal` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </div>
  );
}
