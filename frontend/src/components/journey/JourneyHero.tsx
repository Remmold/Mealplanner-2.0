import { useTranslation } from "react-i18next";
import type { Journey } from "../../api";
import { comparison } from "../../lib/comparisons";
import { useFormat } from "../../lib/journeyFormat";
import { Card } from "../ui";

const R = 52;
const C = 2 * Math.PI * R;

// The top of Resan: one progress ring (share of the way from start to goal) and
// the three numbers that matter — lost, left, weight now — then one line each
// for the goal date, the next milestone and the everyday-object comparison.
export default function JourneyHero({ journey }: { journey: Journey }) {
  const { t } = useTranslation();
  const f = useFormat();
  const start = journey.start!.kg;
  const goal = journey.goal_kg;
  const now = journey.trend_now_kg ?? start;
  const lost = Math.max(0, start - now);
  const hasGoal = goal != null && goal < start;
  const progress = hasGoal
    ? Math.min(1, Math.max(0, journey.motivation?.progress ?? (start - now) / (start - goal)))
    : 0;
  const pct = Math.round(progress * 100);
  const goalDate = journey.projected_goal_date ?? journey.plan_goal_date;
  const next = journey.milestones.find((m) => m.reached_on == null && m.kg < now);
  const cmp = comparison(lost, f.lang);

  return (
    <Card className="journey-hero">
      <div className="journey-hero-top">
        {hasGoal && (
          <div className="hero-ring" role="img" aria-label={t("journey.routeAria", { start: f.kg(start), now: f.kg(now), goal: f.kg(goal), pct })}>
            <svg viewBox="0 0 120 120" aria-hidden>
              <circle className="hero-ring-track" cx={60} cy={60} r={R} />
              <circle className="hero-ring-fill" cx={60} cy={60} r={R}
                strokeDasharray={C} strokeDashoffset={C * (1 - progress)} transform="rotate(-90 60 60)" />
            </svg>
            <div className="hero-ring-text">
              <span className="hero-ring-n">{pct} %</span>
              <span className="hero-ring-label">{t("journey.heroPct")}</span>
            </div>
          </div>
        )}
        <dl className="hero-facts">
          <div><dt>{t("journey.lost")}</dt><dd className="hero-fact-lead">{f.kg(lost)} kg</dd></div>
          {hasGoal && <div><dt>{t("journey.left")}</dt><dd>{f.kg(Math.max(0, now - goal))} kg</dd></div>}
          <div><dt>{t("journey.now")}</dt><dd>{f.kg(now)} kg</dd></div>
        </dl>
      </div>
      <ul className="hero-lines">
        {hasGoal && goalDate && <li>{t("journey.heroGoal", { kg: f.kg(goal), date: f.month(goalDate) })}</li>}
        {next && <li>{t("journey.heroNext", { kg: f.kg(Math.max(0, now - next.kg)), station: f.kg(next.kg) })}</li>}
        <li className="muted">{cmp.now ? t("journey.weightOf", { thing: cmp.now.name }) : t("journey.weightOfNone")}</li>
      </ul>
    </Card>
  );
}
