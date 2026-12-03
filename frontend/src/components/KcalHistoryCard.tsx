import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchKcalHistory, type KcalHistory } from "../api";
import KcalColumns from "./KcalColumns";
import { Card, List, ListRow, ListRowText } from "./ui";
import { isoLocal } from "./WeekStrip";

// kcal over the last four weeks: daily columns against each day's target, and
// each week's total against its budget.
export default function KcalHistoryCard() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [data, setData] = useState<KcalHistory | null>(null);

  useEffect(() => {
    fetchKcalHistory(4).then(setData).catch(() => setData(null));
  }, []);

  if (!data || data.days.every((d) => d.target == null && d.eaten == null)) return null;
  const n = (v: number) => Math.round(v).toLocaleString(lang);
  const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(lang, { day: "numeric", month: "short" });

  return (
    <Card className="col">
      <h3 className="m-0">{t("journey.historyTitle")}</h3>
      <KcalColumns days={data.days} today={isoLocal(new Date())} height={160} labelEvery={7} />
      <List>
        {[...data.weeks].reverse().filter((w) => w.days_so_far > 0).map((w) => (
          <ListRow key={w.week_start}>
            <ListRowText
              title={t("journey.historyWeek", { date: day(w.week_start) })}
              subtitle={t("journey.historyLogged", { logged: w.logged_days, days: w.days_so_far })}
            />
            <span className="kcal-figure">
              {w.balance >= 0
                ? t("journey.historyUnder", { kcal: n(w.balance) })
                : t("journey.historyOver", { kcal: n(-w.balance) })}
            </span>
          </ListRow>
        ))}
      </List>
    </Card>
  );
}
