import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { fetchDayKcal } from "../api";
import { IconButton } from "./ui";

// sv-SE formats as YYYY-MM-DD in the user's local timezone.
export const isoLocal = (d: Date) => d.toLocaleDateString("sv-SE");

export function shiftDay(iso: string, delta: number): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + delta);
  return isoLocal(d);
}

function mondayOf(iso: string): string {
  const d = new Date(`${iso}T12:00:00`);
  return shiftDay(iso, -((d.getDay() + 6) % 7));
}

// Mon–Sun of the selected day's week; a dot marks days with food logged.
// `version` bumps when the day's log changes so the dots refresh.
export default function WeekStrip({
  date, today, onPick, version,
}: {
  date: string;
  today: string;
  onPick: (iso: string) => void;
  version: number;
}) {
  const { t, i18n } = useTranslation();
  const monday = mondayOf(date);
  const days = Array.from({ length: 7 }, (_, i) => shiftDay(monday, i));
  const [kcal, setKcal] = useState<Record<string, number>>({});

  useEffect(() => {
    fetchDayKcal(monday, shiftDay(monday, 6)).then(setKcal).catch(() => setKcal({}));
  }, [monday, version]);

  return (
    <div className="week-strip">
      <IconButton onClick={() => onPick(shiftDay(date, -7))} aria-label={t("today.prevWeek")}>
        <ChevronLeft size={18} />
      </IconButton>
      {days.map((d) => {
        const dt = new Date(`${d}T12:00:00`);
        const cls = ["week-day", d === date && "week-day-active", d === today && "week-day-today"]
          .filter(Boolean).join(" ");
        return (
          <button key={d} type="button" className={cls} disabled={d > today} onClick={() => onPick(d)}
            aria-pressed={d === date}>
            <span className="week-day-name">{dt.toLocaleDateString(i18n.language, { weekday: "short" })}</span>
            <span className="week-day-num">{dt.getDate()}</span>
            <span className={kcal[d] ? "week-day-dot" : "week-day-dot week-day-dot-empty"} aria-hidden />
          </button>
        );
      })}
      <IconButton
        onClick={() => onPick(shiftDay(date, 7) > today ? today : shiftDay(date, 7))}
        disabled={days[6] >= today}
        aria-label={t("today.nextWeek")}
      >
        <ChevronRight size={18} />
      </IconButton>
    </div>
  );
}
