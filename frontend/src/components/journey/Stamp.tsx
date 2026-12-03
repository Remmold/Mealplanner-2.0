import { useId } from "react";
import { useTranslation } from "react-i18next";
import type { JourneyStamp } from "../../api";

// A hand-pressed passport stamp: double ring, words around the rim, the
// achievement in the middle, worn ink (a noise mask) and a slight tilt that is
// the same every time for the same stamp. Weight stamps are terracotta, habit
// stamps sage. Not earned yet: a faint dashed outline.
export function stampFace(s: JourneyStamp, lang: string): string {
  const n = (v: number) => v.toLocaleString(lang);
  const sv = lang.startsWith("sv");
  if (s.id === "goal") return sv ? "MÅL" : "GOAL";
  if (s.id === "halfway") return "½";
  if (s.id.startsWith("kg_")) return `−${n(s.value)} kg`;
  if (s.id.startsWith("pct_")) return `−${n(s.value)} %`;
  if (s.id.startsWith("log_")) return `${n(s.value)} ${sv ? "d" : "d"}`;
  return `${n(s.value)} ${sv ? "v" : "wk"}`;
}

function tilt(id: string): number {
  let h = 0;
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) | 0;
  return ((Math.abs(h) % 17) - 8) * 1.1;  // −8.8° … +8.8°
}

export default function Stamp({ stamp, size = 80, rim }: { stamp: JourneyStamp; size?: number; rim?: string }) {
  const { t, i18n } = useTranslation();
  const uid = useId().replace(/:/g, "");
  const earned = stamp.earned_on != null;
  const top = (rim ?? t(`journey.stampRim.${stamp.kind}`)).toUpperCase();
  const bottom = earned
    ? new Date(`${stamp.earned_on}T12:00:00`).toLocaleDateString(i18n.language, { day: "numeric", month: "short", year: "numeric" }).toUpperCase()
    : "· · ·";
  const face = stampFace(stamp, i18n.language);
  const seed = Math.abs(uid.split("").reduce((a, c) => a + c.charCodeAt(0), 0)) % 97;
  return (
    <svg
      viewBox="0 0 100 100" width={size} height={size}
      className={`stamp ${earned ? `stamp-${stamp.kind}` : "stamp-todo"}`}
      style={earned ? { transform: `rotate(${tilt(stamp.id)}deg)` } : undefined}
      aria-hidden
    >
      <defs>
        <path id={`${uid}t`} d="M 16 50 A 34 34 0 0 1 84 50" />
        <path id={`${uid}b`} d="M 13 50 A 37 37 0 0 0 87 50" />
        {earned && (
          <filter id={`${uid}ink`} x="-10%" y="-10%" width="120%" height="120%">
            <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={seed} result="noise" />
            <feColorMatrix in="noise" type="matrix"
              values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -2.4 1.75" result="mask" />
            <feComposite in="SourceGraphic" in2="mask" operator="in" />
          </filter>
        )}
      </defs>
      <g filter={earned ? `url(#${uid}ink)` : undefined}>
        <circle cx="50" cy="50" r="46" fill="none" stroke="currentColor" strokeWidth={earned ? 3.2 : 1.4}
          strokeDasharray={earned ? undefined : "3 4"} />
        <circle cx="50" cy="50" r="27" fill="none" stroke="currentColor" strokeWidth={earned ? 1.3 : 0.8}
          strokeDasharray={earned ? undefined : "2 3"} />
        <text className="stamp-rim"><textPath href={`#${uid}t`} startOffset="50%" textAnchor="middle">{top}</textPath></text>
        <text className="stamp-rim" dy="7"><textPath href={`#${uid}b`} startOffset="50%" textAnchor="middle">{bottom}</textPath></text>
        <circle cx="14" cy="50" r="1.6" fill="currentColor" />
        <circle cx="86" cy="50" r="1.6" fill="currentColor" />
        <text x="50" y="50" className="stamp-face" textAnchor="middle" dominantBaseline="central"
          fontSize={face.length > 5 ? 13 : face.length > 3 ? 16 : 20}>{face}</text>
      </g>
    </svg>
  );
}
