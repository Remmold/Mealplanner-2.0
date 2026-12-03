import { useTranslation } from "react-i18next";
import type { WeekBudget } from "../api";
import KcalColumns from "./KcalColumns";
import { Card } from "./ui";

// The week as one kcal budget: what's been eaten against it, the balance the
// earlier days carry into `day`, and the catch-up target for the days left.
export default function WeekBudgetCard({ week, day, today }: { week: WeekBudget; day: string; today: string }) {
  const { t, i18n } = useTranslation();
  const n = (v: number) => Math.round(v).toLocaleString(i18n.language);
  const isToday = day === today;
  const b = week.balance_before;

  return (
    <Card className="col">
      <div className="row between">
        <h3 className="m-0">{t("today.weekTitle")}</h3>
        <span className="muted">{t("today.weekEaten", { eaten: n(week.eaten_so_far), budget: n(week.budget) })}</span>
      </div>
      <KcalColumns days={week.days} today={today} />
      {week.adjusted != null && week.base != null && (
        <>
          <p className="m-0">
            {b === 0 ? t("today.weekOnBudget")
              : b > 0 ? t("today.weekSaved", { kcal: n(b) })
                : t("today.weekOverspent", { kcal: n(-b) })}
          </p>
          <p className="m-0">
            {week.adjusted !== week.base
              ? t(isToday ? "today.weekAim" : "today.weekAimThen", {
                  kcal: n(week.adjusted), days: week.remaining_days, base: n(week.base),
                })
              : t("today.weekAimNormal", { kcal: n(week.base) })}
          </p>
          {week.floor_limited && (
            <p className="muted text-small m-0">{t("today.weekFloor", { kcal: n(-week.unabsorbed) })}</p>
          )}
          {week.cap_limited && (
            <p className="muted text-small m-0">{t("today.weekCap", { kcal: n(week.unabsorbed) })}</p>
          )}
        </>
      )}
    </Card>
  );
}
