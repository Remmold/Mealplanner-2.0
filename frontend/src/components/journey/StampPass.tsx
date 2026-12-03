import { useState } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import type { JourneyStamp } from "../../api";
import { useFormat } from "../../lib/journeyFormat";
import { Button, Card } from "../ui";
import Stamp from "./Stamp";

// The passport: earned stamps first (newest first), then the next few to earn
// as faint outlines with what earns them. "Visa alla" opens the rest.
export function stampTitle(s: JourneyStamp, t: TFunction): string {
  switch (s.id === "kg_1" ? "first" : s.id.split("_")[0]) {
    case "first": return t("journey.stamp.firstKg");
    case "kg": return t("journey.stamp.kg", { n: s.value });
    case "pct": return t("journey.stamp.pct", { n: s.value });
    case "halfway": return t("journey.stamp.halfway");
    case "goal": return t("journey.stamp.goal");
    case "log": return t("journey.stamp.log", { count: s.value });
    case "weigh": return t("journey.stamp.weigh", { count: s.value });
    default: return t("journey.stamp.budget", { count: s.value });
  }
}

function stampHow(s: JourneyStamp, t: TFunction, kg: (v: number) => string): string {
  if (s.target_kg != null) return t("journey.stampAt", { kg: kg(s.target_kg) });
  if (s.id.startsWith("log_")) return t("journey.stampHow.log");
  if (s.id.startsWith("weigh_")) return t("journey.stampHow.weigh");
  return t("journey.stampHow.budget");
}

export default function StampPass({ stamps }: { stamps: JourneyStamp[] }) {
  const { t } = useTranslation();
  const f = useFormat();
  const [all, setAll] = useState(false);
  const earned = stamps.filter((s) => s.earned_on).sort((a, b) => b.earned_on!.localeCompare(a.earned_on!));
  const todo = stamps.filter((s) => !s.earned_on);
  const weightTodo = todo.filter((s) => s.kind === "weight");
  const habitTodo = todo.filter((s) => s.kind === "habit");
  const upcoming = all ? todo : [...weightTodo.slice(0, 2), ...habitTodo.slice(0, 2)];

  const how = (s: JourneyStamp) => stampHow(s, t, f.kg);

  return (
    <Card className="col pass">
      <div className="row between baseline wrap">
        <h3 className="m-0">{t("journey.passTitle")}</h3>
        <span className="muted text-small">{t("journey.passCount", { n: earned.length, total: stamps.length })}</span>
      </div>
      {earned.length === 0 && <p className="muted m-0">{t("journey.passEmpty")}</p>}
      <div className="pass-grid">
        {earned.map((s) => (
          <figure key={s.id} className="pass-cell">
            <Stamp stamp={s} />
            <figcaption>{stampTitle(s, t)}</figcaption>
          </figure>
        ))}
        {upcoming.map((s) => (
          <figure key={s.id} className="pass-cell pass-cell-todo">
            <Stamp stamp={s} />
            <figcaption>{stampTitle(s, t)}<span>{how(s)}</span></figcaption>
          </figure>
        ))}
      </div>
      {todo.length > upcoming.length || all ? (
        <Button variant="ghost" size="sm" onClick={() => setAll(!all)}>
          {all ? t("journey.passFewer") : t("journey.passAll", { n: todo.length })}
        </Button>
      ) : null}
    </Card>
  );
}
