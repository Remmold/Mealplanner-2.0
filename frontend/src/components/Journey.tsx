import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { CheckCircle2, Flag } from "lucide-react";
import {
  acceptCheckin, dismissCheckin, fetchJourney, setCalibration,
  type Journey as JourneyData, type JourneyCheckin,
} from "../api";
import JourneyChart, { type JourneyRange } from "./JourneyChart";
import KcalHistoryCard from "./KcalHistoryCard";
import BalanceCard from "./journey/BalanceCard";
import JourneyHero from "./journey/JourneyHero";
import PostcardCard from "./journey/PostcardCard";
import StampPass from "./journey/StampPass";
import StreaksCard from "./journey/StreaksCard";
import { markPostcardSeen } from "../lib/seen";
import { Button, Card, Empty, ErrorBanner, List, ListRow, ListRowText, Stat, Tabs } from "./ui";
import { useFormat } from "../lib/journeyFormat";

// The weekly check-in: last week vs plan, and — when the user's own data says the
// formula is off — a suggested calibration they can accept or skip.
export function CheckinCard({ checkin, onDone }: { checkin: JourneyCheckin; onDone: () => void }) {
  const { t } = useTranslation();
  const f = useFormat();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  const c = checkin;
  return (
    <Card variant="soft" className="col">
      <ErrorBanner>{error}</ErrorBanner>
      <h3 className="m-0">{t("journey.checkinTitle", { from: f.day(c.week_start), to: f.day(c.week_end) })}</h3>
      {c.trend_change_kg != null && (
        <p className="m-0">{t("journey.checkinTrend", { change: f.signed(c.trend_change_kg), plan: f.signed(c.plan_change_kg) })}</p>
      )}
      <p className="m-0">
        {c.avg_intake != null
          ? t("journey.checkinIntake", { kcal: f.kcal(c.avg_intake), days: c.logged_days })
          : t("journey.checkinNoIntake")}
      </p>
      {c.suggested_adjust != null && c.measured_burn != null && c.current_target_kcal != null && c.suggested_target_kcal != null ? (
        <>
          <p className="m-0">
            {t("journey.checkinSuggest", {
              measured: f.kcal(c.measured_burn), formula: f.kcal(c.formula_burn),
              from: f.kcal(c.current_target_kcal), to: f.kcal(c.suggested_target_kcal),
            })}
          </p>
          <div className="row-2">
            <Button variant="primary" disabled={busy} onClick={() => void run(acceptCheckin)}>{t("journey.accept")}</Button>
            <Button variant="ghost" disabled={busy} onClick={() => void run(dismissCheckin)}>{t("journey.dismiss")}</Button>
          </div>
        </>
      ) : (
        <>
          <p className="muted m-0">{c.measured_burn != null ? t("journey.checkinNoChange") : t("journey.checkinWaiting")}</p>
          <div>
            <Button variant="ghost" size="sm" disabled={busy} onClick={() => void run(dismissCheckin)}>{t("journey.close")}</Button>
          </div>
        </>
      )}
    </Card>
  );
}

export type JourneySection = "overview" | "badges" | "details";

export default function Journey({ initialSection = "overview" }: { initialSection?: JourneySection }) {
  const { t } = useTranslation();
  const f = useFormat();
  const [data, setData] = useState<JourneyData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [range, setRange] = useState<JourneyRange>("8w");
  const [section, setSection] = useState<JourneySection>(initialSection);
  const [showExpected, setShowExpected] = useState(false);

  const load = useCallback(() => {
    fetchJourney().then(setData).catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  useEffect(load, [load]);
  useEffect(() => setSection(initialSection), [initialSection]);
  // Opening Resan reads the postcard: Today's banner goes away.
  const postcardWeek = data?.motivation?.postcard?.week_start;
  useEffect(() => { if (postcardWeek) markPostcardSeen(postcardWeek); }, [postcardWeek]);

  if (!data) return <div className="today"><ErrorBanner>{error}</ErrorBanner></div>;
  if (!data.start) {
    return (
      <div className="today">
        <h1>{t("journey.heading")}</h1>
        <Empty>{t("journey.noWeights")}</Empty>
      </div>
    );
  }

  const m = data.measurement;

  return (
    <div className="today col">
      <div className="page-head">
        <h1 className="m-0">{t("journey.heading")}</h1>
        <p className="muted m-0">{t("journey.startedOn", { date: f.day(data.start.day), kg: f.kg(data.start.kg) })}</p>
      </div>
      <ErrorBanner>{error}</ErrorBanner>

      <JourneyHero journey={data} />

      {data.checkin && <CheckinCard checkin={data.checkin} onDone={load} />}

      <Tabs
        className="section-tabs"
        value={section}
        onChange={(v) => setSection(v as JourneySection)}
        aria-label={t("journey.heading")}
        options={[
          { value: "overview", label: t("journey.tabOverview") },
          { value: "badges", label: t("journey.tabBadges") },
          { value: "details", label: t("journey.tabDetails") },
        ]}
      />

      {section === "overview" && (
        <>
          <Card className="col">
            <div className="row between wrap">
              <h3 className="m-0">{t("journey.chartTitle")}</h3>
              <Tabs
                value={range}
                onChange={(v) => setRange(v as JourneyRange)}
                options={[{ value: "8w", label: t("journey.range8w") }, { value: "all", label: t("journey.rangeAll") }]}
              />
            </div>
            {data.goal_kg == null && <p className="muted m-0">{t("journey.noGoal")}</p>}
            <JourneyChart journey={data} range={range} showExpected={showExpected} />
            <div>
              <Button variant="ghost" size="sm" onClick={() => setShowExpected(!showExpected)}>
                {t(showExpected ? "journey.chartHideExpected" : "journey.chartShowExpected")}
              </Button>
            </div>
          </Card>
          {data.motivation?.postcard && <PostcardCard card={data.motivation.postcard} stamps={data.motivation.stamps} />}
        </>
      )}

      {section === "badges" && data.motivation && (
        <>
          <StreaksCard m={data.motivation} />
          <StampPass stamps={data.motivation.stamps} />
        </>
      )}

      {section === "details" && (
        <>
          {data.balance && <BalanceCard b={data.balance} />}
          <KcalHistoryCard />
          {data.formula_burn != null && (
            <Card className="col">
              <h3 className="m-0">{t("journey.burnTitle")}</h3>
              <div className="journey-stats">
                <Stat value={f.kcal(data.formula_burn)} label={t("journey.formulaBurn")} />
                <Stat value={m?.ready && m.burn != null ? f.kcal(m.burn) : "—"} label={t("journey.measuredBurn")} />
                <Stat value={f.kcal(data.calibrated_burn ?? data.formula_burn)} label={t("journey.inUse")} />
              </div>
              {m && (m.ready
                ? <p className="m-0">{t("journey.measuredReady", {
                    weighins: m.weighins, days: m.logged_days, from: f.day(m.window_start), to: f.day(m.window_end),
                    rate: f.signed(m.kg_per_week ?? 0), intake: f.kcal(m.avg_intake ?? 0),
                  })}</p>
                : <p className="m-0">{t("journey.measuredNotReady", {
                    weighins: m.weighins, needW: m.needs_weighins, span: m.span_days, needS: m.needs_span_days,
                    days: m.logged_days, needD: m.needs_logged_days,
                  })}</p>)}
              {data.tdee_adjust_kcal !== 0 && (
                <div className="row-2 wrap">
                  <span>{t("journey.calibration", { kcal: f.signed(data.tdee_adjust_kcal) })}</span>
                  <Button variant="ghost" size="sm" onClick={() => void setCalibration(0).then(load)}>
                    {t("journey.resetCalibration")}
                  </Button>
                </div>
              )}
              <p className="muted text-small m-0">{t("journey.burnExplain")}</p>
            </Card>
          )}
          {data.milestones.length > 0 && (
            <Card className="col">
              <h3 className="m-0">{t("journey.milestonesTitle")}</h3>
              <List>
                {data.milestones.map((ms) => {
                  const isGoal = ms.kg === data.goal_kg;
                  const when = ms.reached_on
                    ? t("journey.milestoneReached", { date: f.day(ms.reached_on) })
                    : [ms.plan_date && t("journey.milestonePlan", { date: f.day(ms.plan_date) }),
                       ms.projected_date && t("journey.milestoneProjected", { date: f.day(ms.projected_date) })]
                      .filter(Boolean).join(" · ");
                  return (
                    <ListRow key={ms.kg}>
                      {ms.reached_on
                        ? <CheckCircle2 size={18} className="milestone-done" aria-hidden />
                        : <Flag size={18} className="muted" aria-hidden />}
                      <ListRowText
                        title={`${f.kg(ms.kg)} kg${isGoal ? ` · ${t("journey.milestoneGoal")}` : ""}`}
                        subtitle={when}
                      />
                    </ListRow>
                  );
                })}
              </List>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
