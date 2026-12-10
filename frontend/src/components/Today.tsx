import type { JourneySection } from "./Journey";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Apple, CalendarCheck, Coffee, Mail, Sandwich, Target, UtensilsCrossed } from "lucide-react";
import {
  fetchBodyProfile, fetchDay, fetchJourney, fetchWeekBudget, fetchWeights, saveWeight,
  type BodyProfileOut, type DayLog, type FoodEntry, type JourneyMotivation, type JourneyStamp, type MealSlot,
  type WeekBudget, type WeightPoint,
} from "../api";
import AddFoodSheet from "./AddFoodSheet";
import EditFoodEntry from "./EditFoodEntry";
import { SLOTS } from "./FoodDetail";
import DayPaceLine, { useDayPace } from "./DayPaceLine";
import { snackBudget } from "../lib/dayPace";
import GoalForm from "./GoalForm";
import MealCard from "./MealCard";
import { CalorieRing, MacroBars, WeightChart } from "./TodayCharts";
import WeekBudgetCard from "./WeekBudgetCard";
import StampCelebration from "./journey/StampCelebration";
import { isoWeek } from "../lib/journeyFormat";
import { markStampsSeen, postcardSeen, seenStamps } from "../lib/seen";
import WeekStrip, { isoLocal } from "./WeekStrip";
import { Button, Card, ErrorBanner, IconButton, Input, SpeedDial, Stat } from "./ui";

const SLOT_ICONS: Record<MealSlot, typeof Coffee> = {
  breakfast: Coffee, lunch: Sandwich, dinner: UtensilsCrossed, snack: Apple,
};

// Stamps earned since this device last looked. On a device's first look only a
// stamp from the past week is celebrated; older ones go straight into the pass.
function newStamps(m: JourneyMotivation | null): { stamp: JourneyStamp; all: string[] } | null {
  if (!m) return null;
  const earned = m.stamps.filter((s) => s.earned_on).sort((a, b) => b.earned_on!.localeCompare(a.earned_on!));
  const seen = seenStamps();
  if (seen === null) {
    const weekAgo = isoLocal(new Date(Date.now() - 7 * 86_400_000));
    const recent = earned.filter((s) => s.earned_on! >= weekAgo);
    markStampsSeen(earned.filter((s) => !recent.includes(s)).map((s) => s.id));
    return recent.length ? { stamp: recent[0], all: recent.map((s) => s.id) } : null;
  }
  const fresh = earned.filter((s) => !seen.has(s.id));
  return fresh.length ? { stamp: fresh[0], all: fresh.map((s) => s.id) } : null;
}

function eatenBySlot(day: DayLog): Record<MealSlot, number> {
  const out: Record<MealSlot, number> = { breakfast: 0, lunch: 0, dinner: 0, snack: 0 };
  for (const e of day.entries) out[e.slot] += e.totals.kcal;
  return out;
}

export default function Today({ onOpenJourney }: { onOpenJourney: (section?: JourneySection) => void }) {
  const { t, i18n } = useTranslation();
  const [checkinReady, setCheckinReady] = useState(false);
  const todayIso = isoLocal(new Date());
  const [date, setDate] = useState(todayIso);
  const [day, setDay] = useState<DayLog | null>(null);
  const [week, setWeek] = useState<WeekBudget | null>(null);
  const [version, setVersion] = useState(0);
  const [profile, setProfile] = useState<BodyProfileOut | null>(null);
  const [weights, setWeights] = useState<WeightPoint[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [addTo, setAddTo] = useState<MealSlot | null>(null);
  const [editing, setEditing] = useState<FoodEntry | null>(null);
  const [goalOpen, setGoalOpen] = useState(false);
  const [weightInput, setWeightInput] = useState("");
  const [motivation, setMotivation] = useState<JourneyMotivation | null>(null);
  const [celebrate, setCelebrate] = useState<{ stamp: JourneyStamp; all: string[] } | null>(null);
  const pace = useDayPace(date === todayIso ? profile?.day_pace : null, day?.meal_targets);

  const reloadDay = useCallback(async () => {
    try {
      const [d, w] = await Promise.all([fetchDay(date), fetchWeekBudget(date).catch(() => null)]);
      setDay(d);
      setWeek(w);
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [date]);

  useEffect(() => { void reloadDay(); }, [reloadDay]);

  useEffect(() => {
    fetchBodyProfile().then(setProfile).catch(() => setProfile(null));
    fetchWeights(90).then(setWeights).catch(() => setWeights([]));
    fetchJourney().then((j) => {
      setCheckinReady(j.checkin != null);
      setMotivation(j.motivation);
      setCelebrate(newStamps(j.motivation));
    }).catch(() => setCheckinReady(false));
  }, []);

  function closeCelebration(open: boolean) {
    if (celebrate) markStampsSeen(celebrate.all);
    setCelebrate(null);
    if (open) onOpenJourney("badges");
  }

  async function logWeight() {
    const w = Number(weightInput.replace(",", "."));
    if (!w) return;
    await saveWeight(todayIso, w);
    setWeightInput("");
    setWeights(await fetchWeights(90));
    setProfile(await fetchBodyProfile());
    await reloadDay();
  }

  const targets = day?.targets ?? null;
  const dateLabel = new Date(`${date}T12:00:00`).toLocaleDateString(i18n.language, {
    weekday: "long", day: "numeric", month: "long",
  });
  const latest = weights.length ? weights[weights.length - 1] : null;
  const first = weights.length ? weights[0] : null;

  return (
    <div className="today today-with-dial">
      <div className="today-head">
        <h1 className="m-0">{date === todayIso ? t("today.heading") : dateLabel}</h1>
        {date === todayIso
          ? <p className="muted m-0">{dateLabel}</p>
          : <Button variant="ghost" size="sm" onClick={() => setDate(todayIso)}>{t("today.backToToday")}</Button>}
      </div>
      <WeekStrip date={date} today={todayIso} onPick={setDate} version={version} />

      <ErrorBanner>{error}</ErrorBanner>

      {motivation?.postcard && !postcardSeen(motivation.postcard.week_start) && (
        <Card variant="soft" className="row mb-3">
          <Mail size={20} aria-hidden />
          <span className="flex-1">{t("journey.pcBanner", { n: isoWeek(motivation.postcard.week_start) })}</span>
          <Button size="sm" onClick={() => onOpenJourney()}>{t("journey.pcRead")}</Button>
        </Card>
      )}

      {celebrate && (
        <StampCelebration stamp={celebrate.stamp} more={celebrate.all.length - 1}
          onClose={() => closeCelebration(false)} onOpen={() => closeCelebration(true)} />
      )}

      {checkinReady && (
        <Card variant="soft" className="row mb-3">
          <CalendarCheck size={20} aria-hidden />
          <span className="flex-1">{t("journey.checkinBanner")}</span>
          <Button size="sm" onClick={() => onOpenJourney()}>{t("journey.open")}</Button>
        </Card>
      )}

      <Card className="today-summary">
        {targets && day ? (
          <>
            <div className="today-ring-row">
              <Stat value={Math.round(day.totals.kcal)} label={t("today.eaten")} />
              <CalorieRing eaten={day.totals.kcal} target={targets.kcal} expected={pace?.expected} />
              <Stat value={targets.kcal} label={t("today.goal")} onClick={() => setGoalOpen(true)} aria-label={t("today.editGoal")} />
            </div>
            {day.base_target_kcal != null && day.base_target_kcal !== targets.kcal && (
              <p className="muted text-small text-center m-0">
                {t("today.adjustedNote", { kcal: day.base_target_kcal.toLocaleString(i18n.language) })}
              </p>
            )}
            {pace && <DayPaceLine pace={pace} eaten={day.totals.kcal} eatenBySlot={eatenBySlot(day)} />}
            <MacroBars totals={day.totals} targets={targets} />
            <IconButton className="today-goal-btn" onClick={() => setGoalOpen(true)} aria-label={t("today.editGoal")}>
              <Target size={18} />
            </IconButton>
          </>
        ) : (
          <div>
            <h3 className="m-0">{t("today.noTargetTitle")}</h3>
            <p className="muted">{t("today.noTargetBody")}</p>
            <Button variant="primary" onClick={() => setGoalOpen(true)} disabled={!profile}>
              {t("today.setGoal")}
            </Button>
          </div>
        )}
      </Card>

      {week && targets && (
        <div className="mt-4">
          <WeekBudgetCard week={week} day={date} today={todayIso} />
        </div>
      )}

      <div className="col mt-4">
        {SLOTS.map((s) => (
          <MealCard
            key={s}
            slot={s}
            entries={day?.entries.filter((e) => e.slot === s) ?? []}
            budget={s === "snack" && pace && day ? snackBudget(pace.now, pace.pace, pace.budgets, eatenBySlot(day))
              : day?.meal_targets?.[s] ?? null}
            onAdd={() => setAddTo(s)}
            onOpen={setEditing}
          />
        ))}
      </div>

      <Card className="mt-5">
        <div className="row">
          <h3 className="m-0">{t("today.weight")}</h3>
          {latest && (
            <span className="muted ml-auto">
              <strong className="weight-latest">{latest.weight_kg.toFixed(1)} kg</strong>
              {first && first !== latest && (
                <> · {t("today.weightChange", {
                  delta: (latest.weight_kg - first.weight_kg).toFixed(1),
                  days: Math.round((Date.parse(latest.logged_on) - Date.parse(first.logged_on)) / 86400000),
                })}</>
              )}
            </span>
          )}
        </div>
        {weights.length >= 2 ? <WeightChart points={weights} /> : !latest && <p className="muted">{t("today.noWeights")}</p>}
        <div className="row mt-3">
          <Input
            numeric
            inputMode="decimal"
            value={weightInput}
            onChange={(e) => setWeightInput(e.target.value)}
            aria-label={t("today.weightKg")}
          />
          <span className="muted">{t("today.weightKg")}</span>
          <Button size="sm" onClick={logWeight} disabled={!weightInput}>{t("today.logWeight")}</Button>
        </div>
      </Card>

      <SpeedDial
        className="mobile-only"
        question={t("today.fabQuestion")}
        label={t("today.fabLabel")}
        closeLabel={t("today.fabClose")}
        options={SLOTS.map((s) => {
          const Icon = SLOT_ICONS[s];
          return { key: s, label: t(`today.slot.${s}`), icon: <Icon size={24} />, onSelect: () => setAddTo(s) };
        })}
      />

      {addTo && (
        <AddFoodSheet
          date={date}
          slot={addTo}
          onClose={() => setAddTo(null)}
          onLogged={() => void reloadDay()}
        />
      )}

      {editing && (
        <EditFoodEntry entry={editing} onClose={() => setEditing(null)} onChanged={() => void reloadDay()} />
      )}

      {goalOpen && profile && (
        <GoalForm
          profile={profile}
          today={todayIso}
          onClose={() => setGoalOpen(false)}
          onSaved={async (p) => {
            setProfile(p);
            setGoalOpen(false);
            setWeights(await fetchWeights(90));
            await reloadDay();
          }}
        />
      )}
    </div>
  );
}
