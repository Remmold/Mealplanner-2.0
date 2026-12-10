import { useState, type MouseEvent } from "react";
import { useTranslation } from "react-i18next";
import type { Targets, Totals, WeightPoint } from "../api";
import { Stat } from "./ui";

// One hue throughout: each bar/ring is its own labelled element, so identity is
// carried by text, never by color. Terracotta only marks "over target", always
// paired with the "kcal over" label.

const RING_R = 52;
const RING_C = 2 * Math.PI * RING_R;

// `expected` (day pace on) adds a tick across the ring where the user would be by
// now on their meal times: the arc short of it = under pace, past it = over.
export function CalorieRing({ eaten, target, expected }: { eaten: number; target: number; expected?: number }) {
  const { t } = useTranslation();
  const over = eaten > target;
  const frac = target > 0 ? Math.min(1, eaten / target) : 0;
  const remaining = Math.round(Math.abs(target - eaten));
  const tick = expected && target > 0 ? ringTick(Math.min(1, expected / target)) : null;
  const label = expected != null
    ? t("today.eatenOfTargetPace", { eaten: Math.round(eaten), target, expected })
    : t("today.eatenOfTarget", { eaten: Math.round(eaten), target });
  return (
    <div className="ring" role="img" aria-label={label}>
      <svg viewBox="0 0 120 120" className="ring-svg">
        <circle className="ring-track" cx="60" cy="60" r={RING_R} />
        <circle
          className={over ? "ring-fill ring-fill-over" : "ring-fill"}
          cx="60" cy="60" r={RING_R}
          strokeDasharray={`${frac * RING_C} ${RING_C}`}
          transform="rotate(-90 60 60)"
        />
        {tick && (
          <>
            <line className="ring-tick-halo" {...tick} />
            <line className="ring-tick" {...tick} />
          </>
        )}
      </svg>
      <div className="ring-center">
        <span className="ring-value">{remaining}</span>
        <span className="ring-label">{over ? t("today.kcalOver") : t("today.kcalLeft")}</span>
      </div>
    </div>
  );
}

// A radial line across the track at `frac` of the way round, clockwise from the top.
function ringTick(frac: number) {
  const a = frac * 2 * Math.PI;
  const at = (r: number) => [60 + r * Math.sin(a), 60 - r * Math.cos(a)];
  const [x1, y1] = at(RING_R - 9);
  const [x2, y2] = at(RING_R + 9);
  return { x1, y1, x2, y2 };
}

export function MacroBars({ totals, targets }: { totals: Totals; targets: Targets }) {
  const { t } = useTranslation();
  const rows = [
    { key: "protein", label: t("today.protein"), eaten: totals.protein_g, target: targets.protein_g },
    { key: "carbs", label: t("today.carbs"), eaten: totals.carbs_g, target: targets.carbs_g },
    { key: "fat", label: t("today.fat"), eaten: totals.fat_g, target: targets.fat_g },
  ];
  return (
    <div className="macro-bars">
      {rows.map((r) => (
        <div key={r.key} className="macro-row">
          <div className="macro-head">
            <span>{r.label}</span>
            <span className="muted">
              {t("today.gramsOf", { eaten: Math.round(r.eaten), target: r.target })}
            </span>
          </div>
          <div className="macro-track">
            <div
              className="macro-fill"
              style={{ width: `${r.target > 0 ? Math.min(100, (r.eaten / r.target) * 100) : 0}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}

// kcal for a portion plus its three macros, e.g. in the food detail.
export function MacroSummary({ totals }: { totals: Totals }) {
  const { t } = useTranslation();
  const cells = [
    { key: "kcal", value: Math.round(totals.kcal), label: t("today.kcal") },
    { key: "protein", value: `${Math.round(totals.protein_g)} g`, label: t("today.protein") },
    { key: "carbs", value: `${Math.round(totals.carbs_g)} g`, label: t("today.carbs") },
    { key: "fat", value: `${Math.round(totals.fat_g)} g`, label: t("today.fat") },
  ];
  return (
    <div className="macro-summary">
      {cells.map((c) => (
        <Stat key={c.key} value={c.value} label={c.label} />
      ))}
    </div>
  );
}

const W = 300;
const H = 90;
const PAD = 8;

export function WeightChart({ points }: { points: WeightPoint[] }) {
  const { t, i18n } = useTranslation();
  const [hover, setHover] = useState<number | null>(null);
  if (points.length < 2) return null;

  const ts = points.map((p) => new Date(p.logged_on).getTime());
  const ws = points.map((p) => p.weight_kg);
  const t0 = ts[0];
  const t1 = ts[ts.length - 1];
  const lo = Math.min(...ws) - 0.5;
  const hi = Math.max(...ws) + 0.5;
  const x = (v: number) => PAD + ((v - t0) / Math.max(1, t1 - t0)) * (W - 2 * PAD);
  const y = (v: number) => PAD + (1 - (v - lo) / (hi - lo)) * (H - 2 * PAD);
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(ts[i]).toFixed(1)},${y(p.weight_kg).toFixed(1)}`).join(" ");

  function onMove(e: MouseEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * W;
    let best = 0;
    for (let i = 1; i < ts.length; i++) {
      if (Math.abs(x(ts[i]) - px) < Math.abs(x(ts[best]) - px)) best = i;
    }
    setHover(best);
  }

  const fmt = (d: string) =>
    new Date(d).toLocaleDateString(i18n.language, { day: "numeric", month: "short" });
  const h = hover !== null ? points[hover] : null;

  return (
    <div className="weight-chart">
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="weight-svg"
        role="img"
        aria-label={t("today.weightChartLabel")}
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
      >
        <path className="weight-line" d={path} />
        {hover !== null && (
          <>
            <line className="weight-crosshair" x1={x(ts[hover])} x2={x(ts[hover])} y1={0} y2={H} />
            <circle className="weight-dot" cx={x(ts[hover])} cy={y(ws[hover])} r={4} />
          </>
        )}
      </svg>
      {h && (
        <div
          className="chart-tooltip"
          style={{ left: `${(x(ts[hover!]) / W) * 100}%` }}
        >
          <strong>{h.weight_kg.toFixed(1)} kg</strong> · {fmt(h.logged_on)}
        </div>
      )}
      <div className="weight-axis muted">
        <span>{fmt(points[0].logged_on)}</span>
        <span>{fmt(points[points.length - 1].logged_on)}</span>
      </div>
      <div className="sr-only"><table>
        <caption>{t("today.weightChartLabel")}</caption>
        <tbody>
          {points.map((p) => (
            <tr key={p.logged_on}><td>{p.logged_on}</td><td>{p.weight_kg}</td></tr>
          ))}
        </tbody>
      </table></div>
    </div>
  );
}
