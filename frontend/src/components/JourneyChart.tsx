import { useId, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { useTranslation } from "react-i18next";
import type { Journey, JourneyPoint } from "../api";

// Plan (neutral, dashed reference), expected-from-logging (blue) and actual
// trend + weigh-ins (terracotta). The blue/terracotta pair passed the dataviz
// palette validator on the card surface (CVD ΔE 19, normal 26); identity also
// rides on the dash pattern and the legend, never on colour alone.

export type JourneyRange = "8w" | "all";

// The SVG is drawn at its real pixel width (measured), so 11–12 px labels stay
// readable on a phone instead of shrinking with a fixed viewBox.
const H = 240;
const PL = 44;
const PR = 56;
const PT = 14;
const PB = 28;
const DAY = 86400000;

interface P { t: number; kg: number; assumed: boolean }

const toT = (iso: string) => new Date(`${iso}T12:00:00`).getTime();
const pts = (xs: JourneyPoint[]): P[] => xs.map((p) => ({ t: toT(p.day), kg: p.kg, assumed: p.assumed }));

// The smallest 1/2/5×10ⁿ step giving at most 6 intervals (about 4–6 ticks).
function niceStep(span: number): number {
  const pow = 10 ** Math.floor(Math.log10(span / 6 || 1));
  for (const m of [1, 2, 5, 10]) if (span / (m * pow) <= 6) return m * pow;
  return 10 * pow;
}

// Linear interpolation inside the series' span; null outside it.
function valueAt(series: P[], t: number): number | null {
  if (!series.length || t < series[0].t || t > series[series.length - 1].t) return null;
  for (let i = 1; i < series.length; i++) {
    const a = series[i - 1];
    const b = series[i];
    if (t <= b.t) return b.t === a.t ? b.kg : a.kg + ((t - a.t) / (b.t - a.t)) * (b.kg - a.kg);
  }
  return series[series.length - 1].kg;
}

// Points inside [t0, t1] plus the nearest one outside on each side, so lines
// run to the plot edge (the clip path trims them).
function visible(series: P[], t0: number, t1: number): P[] {
  const i0 = Math.max(0, series.findIndex((p) => p.t >= t0) - 1);
  let i1 = series.findIndex((p) => p.t > t1);
  i1 = i1 === -1 ? series.length : i1 + 1;
  return series.slice(i0, i1);
}

export default function JourneyChart({ journey, range }: { journey: Journey; range: JourneyRange }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [hover, setHover] = useState<number | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(640);
  const clipId = `journey-plot-${useId()}`;

  useLayoutEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setW(Math.max(280, Math.round(entry.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const data = useMemo(() => {
    const plan = pts(journey.plan);
    const expected = pts(journey.expected);
    const projection = pts(journey.projection);
    const trend = pts(journey.trend);
    const weights = pts(journey.weights);
    const today = toT(new Date().toLocaleDateString("sv-SE"));
    const start = weights.length ? weights[0].t : today;
    const ends = [today + 28 * DAY, ...[journey.plan_goal_date, journey.projected_goal_date]
      .filter((d): d is string => !!d).map(toT)];
    const t0 = range === "8w" ? Math.max(start, today - 56 * DAY) : start;
    const t1 = range === "8w" ? today + 28 * DAY : Math.min(Math.max(...ends), start + 5 * 365 * DAY);
    const series = {
      plan: visible(plan, t0, t1),
      expected: visible(expected, t0, t1),
      projection: visible(projection, t0, t1),
      trend: visible(trend, t0, t1),
      weights: weights.filter((p) => p.t >= t0 && p.t <= t1),
    };
    const inside = [
      ...series.plan, ...series.expected, ...series.projection, ...series.trend, ...series.weights,
    ].filter((p) => p.t >= t0 && p.t <= t1).map((p) => p.kg);
    if (journey.goal_kg != null && range === "all") inside.push(journey.goal_kg);
    let lo = Math.min(...inside);
    let hi = Math.max(...inside);
    if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
    if (hi - lo < 2) { lo -= 1; hi += 1; }
    const step = niceStep(hi - lo);
    lo = Math.floor((lo - 0.5) / step) * step;
    hi = Math.ceil((hi + 0.5) / step) * step;
    return { series, all: { plan, expected, projection, trend, weights }, today, t0, t1, lo, hi, step };
  }, [journey, range]);

  const { series, all, today, t0, t1, lo, hi, step } = data;
  const x = (tt: number) => PL + ((tt - t0) / Math.max(1, t1 - t0)) * (W - PL - PR);
  const y = (kg: number) => PT + (1 - (kg - lo) / (hi - lo)) * (H - PT - PB);
  const path = (xs: P[]) => xs.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.kg).toFixed(1)}`).join("");
  const segments = (xs: P[], assumed: boolean) => xs.slice(1)
    .map((p, i) => (p.assumed === assumed ? `M${x(xs[i].t).toFixed(1)},${y(xs[i].kg).toFixed(1)}L${x(p.t).toFixed(1)},${y(p.kg).toFixed(1)}` : ""))
    .join("");

  const yTicks: number[] = [];
  for (let v = lo; v <= hi + 1e-9; v += step) yTicks.push(Math.round(v * 10) / 10);
  const nx = Math.max(2, Math.min(5, Math.floor((W - PL - PR) / 100)));
  const xTicks = Array.from({ length: nx + 1 }, (_, i) => t0 + (i / nx) * (t1 - t0));
  const fmtDay = (tt: number) => new Date(tt).toLocaleDateString(lang, { day: "numeric", month: "short" });
  // Multi-year ranges label month + year; day + month alone would hide the year.
  const fmtTick = (tt: number) => (t1 - t0 > 300 * DAY
    ? new Date(tt).toLocaleDateString(lang, { month: "short", year: "numeric" })
    : fmtDay(tt));
  const fmtKg = (kg: number) => kg.toLocaleString(lang, { maximumFractionDigits: 1 });
  const goal = journey.goal_kg;
  const lastTrend = series.trend.length ? all.trend[all.trend.length - 1] : null;

  function onMove(e: PointerEvent<SVGRectElement>) {
    const box = e.currentTarget.ownerSVGElement!.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    const tt = Math.min(t1, Math.max(t0, t0 + ((px - PL) / (W - PL - PR)) * (t1 - t0)));
    setHover(t0 + Math.round((tt - t0) / DAY) * DAY);
  }

  const h = hover;
  const tip = h == null ? null : {
    plan: valueAt(all.plan, h),
    expected: h <= today ? valueAt(all.expected, h) : valueAt(all.projection, h),
    trend: valueAt(all.trend, h),
    weighin: all.weights.find((p) => Math.abs(p.t - h) < DAY / 2)?.kg ?? null,
  };

  return (
    <div className="journey-chart" ref={boxRef}>
      <svg viewBox={`0 0 ${W} ${H}`} className="journey-svg" role="img" aria-label={t("journey.chartTitle")}>
        <defs>
          <clipPath id={clipId}>
            <rect x={PL} y={0} width={W - PL - PR} height={H} />
          </clipPath>
        </defs>
        {yTicks.map((v) => (
          <g key={v}>
            <line className="chart-grid" x1={PL} x2={W - PR} y1={y(v)} y2={y(v)} />
            <text className="chart-tick" x={PL - 6} y={y(v) + 4} textAnchor="end">{fmtKg(v)}</text>
          </g>
        ))}
        {xTicks.map((tt, i) => (
          <text key={i} className="chart-tick" x={x(tt)} y={H - 8}
            textAnchor={i === 0 ? "start" : i === nx ? "end" : "middle"}>{fmtTick(tt)}</text>
        ))}
        <g clipPath={`url(#${clipId})`}>
          {goal != null && goal >= lo && goal <= hi && (
            <>
              <line className="chart-ref" x1={PL} x2={W - PR} y1={y(goal)} y2={y(goal)} />
              <text className="chart-tick" x={PL + 4} y={y(goal) - 4}>{t("journey.goalLine", { kg: fmtKg(goal) })}</text>
            </>
          )}
          {today >= t0 && today <= t1 && (
            <line className="chart-ref" x1={x(today)} x2={x(today)} y1={PT} y2={H - PB} />
          )}
          <path className="series-line series-plan" d={path(series.plan)} />
          <path className="series-line series-expected" d={segments(series.expected, false)} />
          <path className="series-line series-expected series-assumed" d={segments(series.expected, true)} />
          <path className="series-line series-expected series-assumed series-ahead" d={path(series.projection)} />
          <path className="series-line series-actual" d={path(series.trend)} />
          {series.weights.map((p) => (
            <circle key={p.t} className="series-dot series-actual" cx={x(p.t)} cy={y(p.kg)} r={4} />
          ))}
          {h != null && <line className="chart-crosshair" x1={x(h)} x2={x(h)} y1={PT} y2={H - PB} />}
        </g>
        {lastTrend && lastTrend.t >= t0 && lastTrend.t <= t1 && (
          <text className="chart-label" x={x(lastTrend.t) + 8} y={y(lastTrend.kg) + 4}>{fmtKg(lastTrend.kg)}</text>
        )}
        {today >= t0 && today <= t1 && (
          <text className="chart-tick" x={x(today)} y={PT - 2} textAnchor="middle">{t("journey.today")}</text>
        )}
        <rect x={PL} y={PT} width={W - PL - PR} height={H - PT - PB} fill="transparent"
          onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)} />
      </svg>

      {tip && h != null && (
        <div className="chart-tooltip journey-tooltip" style={{ left: `${(x(h) / W) * 100}%` }}>
          <strong>{fmtDay(h)}</strong>
          {tip.plan != null && <div>{t("journey.tooltipPlan")}: {fmtKg(tip.plan)} kg</div>}
          {tip.expected != null && <div>{t("journey.tooltipExpected")}: {fmtKg(tip.expected)} kg</div>}
          {tip.trend != null && <div>{t("journey.tooltipTrend")}: {fmtKg(tip.trend)} kg</div>}
          {tip.weighin != null && <div>{t("journey.tooltipWeighin")}: {fmtKg(tip.weighin)} kg</div>}
        </div>
      )}

      <div className="chart-legend">
        <span className="legend-item">
          <svg className="legend-key" viewBox="0 0 24 8"><path className="series-line series-plan" d="M0,4L24,4" /></svg>
          {t("journey.plan")}
        </span>
        <span className="legend-item">
          <svg className="legend-key" viewBox="0 0 24 8"><path className="series-line series-expected" d="M0,4L24,4" /></svg>
          {t("journey.expected")}
        </span>
        <span className="legend-item">
          <svg className="legend-key" viewBox="0 0 24 8">
            <path className="series-line series-actual" d="M0,4L24,4" />
            <circle className="series-dot series-actual" cx={12} cy={4} r={3} />
          </svg>
          {t("journey.actual")}
        </span>
      </div>
      <p className="muted text-small m-0">{t("journey.expectedAssumed")}</p>

      <table className="sr-only">
        <caption>{t("journey.tableCaption")}</caption>
        <tbody>
          {all.weights.map((p) => (
            <tr key={p.t}>
              <td>{fmtDay(p.t)}</td>
              <td>{fmtKg(p.kg)} kg</td>
              <td>{valueAt(all.expected, p.t) != null ? `${fmtKg(valueAt(all.expected, p.t)!)} kg` : ""}</td>
              <td>{valueAt(all.plan, p.t) != null ? `${fmtKg(valueAt(all.plan, p.t)!)} kg` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
