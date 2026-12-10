import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  DEFAULT_DAY_PACE, DEFAULT_MEAL_SPLIT, previewBodyProfile, saveBodyProfile, saveDayPace, saveMealSplit, saveWeight,
  type Activity, type BodyProfile, type BodyProfileOut, type DayPace, type MealSplit, type Sex,
} from "../api";
import { paceValid } from "../lib/dayPace";
import { rebalance, sameSplit, splitKcal } from "../lib/mealSplit";
import { SLOTS } from "./FoodDetail";
import { Button, Card, ErrorBanner, Field, Input, Modal, Select, Slider, Stat, Tabs } from "./ui";

const ACTIVITIES: Activity[] = ["sedentary", "light", "moderate", "active", "very_active"];
const PACES = ["0.25", "0.5", "0.75", "1"];

const num = (s: string): number | null => {
  const n = Number(s.replace(",", "."));
  return s.trim() === "" || Number.isNaN(n) ? null : n;
};

// The daily-calorie calculator. Every change re-asks the server what the
// targets would be (the same calculation Today uses; nothing is saved until
// "Save"), so the result below the fields is always current.
export default function GoalForm({
  profile,
  today,
  onSaved,
  onClose,
}: {
  profile: BodyProfileOut;
  today: string;
  onSaved: (p: BodyProfileOut) => void;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [sex, setSex] = useState<Sex>(profile.sex ?? "male");
  const [birthYear, setBirthYear] = useState(String(profile.birth_year ?? ""));
  const [height, setHeight] = useState(String(profile.height_cm ?? ""));
  const [weight, setWeight] = useState(String(profile.current_weight_kg ?? ""));
  const [goal, setGoal] = useState(String(profile.goal_weight_kg ?? ""));
  const [activity, setActivity] = useState<Activity>(profile.activity);
  const [loss, setLoss] = useState(String(profile.weekly_loss_kg));
  const [override, setOverride] = useState(String(profile.kcal_target_override ?? ""));
  const [preview, setPreview] = useState<BodyProfileOut>(profile);
  const [pace, setPace] = useState<DayPace>(profile.day_pace ?? DEFAULT_DAY_PACE);
  const paceChanged = JSON.stringify(pace) !== JSON.stringify(profile.day_pace ?? DEFAULT_DAY_PACE);
  const setTime = (key: keyof DayPace) => (e: { target: { value: string } }) =>
    setPace((p) => ({ ...p, [key]: e.target.value }));
  const [split, setSplit] = useState<MealSplit>(profile.meal_split ?? DEFAULT_MEAL_SPLIT);
  const splitChanged = !sameSplit(split, profile.meal_split ?? DEFAULT_MEAL_SPLIT);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const draft: BodyProfile = useMemo(() => ({
    sex,
    birth_year: num(birthYear),
    height_cm: num(height),
    activity,
    goal_weight_kg: num(goal),
    weekly_loss_kg: num(loss) ?? 0.5,
    kcal_target_override: num(override),
  }), [sex, birthYear, height, activity, goal, loss, override]);
  const draftWeight = num(weight);

  useEffect(() => {
    const ctrl = new AbortController();
    const id = window.setTimeout(() => {
      previewBodyProfile(draft, draftWeight, ctrl.signal).then(setPreview).catch(() => {});
    }, 250);
    return () => { window.clearTimeout(id); ctrl.abort(); };
  }, [draft, draftWeight]);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      if (draftWeight !== null && draftWeight !== profile.current_weight_kg) await saveWeight(today, draftWeight);
      let out = await saveBodyProfile(draft);
      if (paceChanged) out = await saveDayPace(pace);
      if (splitChanged) out = await saveMealSplit(split);
      onSaved(out);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  const lang = i18n.language;
  const fmt = (n: number) => n.toLocaleString(lang.startsWith("sv") ? "sv-SE" : "en-GB");
  const tg = preview.targets;
  const goalDate = preview.weeks_to_goal != null
    ? new Date(Date.now() + preview.weeks_to_goal * 7 * 86400000)
      .toLocaleDateString(lang, { month: "long", year: "numeric" })
    : null;

  return (
    <Modal open onClose={onClose} title={t("today.goalTitle")}>
      <ErrorBanner>{error}</ErrorBanner>
      <div className="goal-grid">
        <Field className="field-col">
          {t("today.sex")}
          <Select
            value={sex}
            onChange={(v) => setSex(v as Sex)}
            options={[{ value: "male", label: t("today.male") }, { value: "female", label: t("today.female") }]}
          />
        </Field>
        <Field className="field-col">
          {t("today.birthYear")}
          <Input numeric inputMode="numeric" value={birthYear} onChange={(e) => setBirthYear(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.heightCm")}
          <Input numeric inputMode="decimal" value={height} onChange={(e) => setHeight(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.currentWeight")}
          <Input numeric inputMode="decimal" value={weight} onChange={(e) => setWeight(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.goalWeight")}
          <Input numeric inputMode="decimal" value={goal} onChange={(e) => setGoal(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.weeklyLoss")}
          <Select
            value={loss}
            onChange={setLoss}
            options={PACES.map((v) => ({ value: v, label: t("today.perWeek", { kg: Number(v).toLocaleString(lang) }) }))}
          />
        </Field>
        <Field className="field-col goal-wide">
          {t("today.activity")}
          <Select
            value={activity}
            onChange={(v) => setActivity(v as Activity)}
            options={ACTIVITIES.map((a) => ({ value: a, label: t(`today.activityLevels.${a}`) }))}
          />
        </Field>
        <Field className="field-col goal-wide">
          {t("today.kcalOverride")}
          <Input numeric inputMode="numeric" value={override} onChange={(e) => setOverride(e.target.value)} />
        </Field>
      </div>

      <Card variant="soft" className="mt-4" aria-live="polite">
        {tg ? (
          <div className="col">
            <div className="row between">
              <Stat value={fmt(tg.tdee)} label={t("today.maintenance")} />
              <Stat className="stat-lg" value={fmt(tg.kcal)} label={t("today.dailyTarget")} />
              <Stat value={`${tg.protein_g} g`} label={t("today.protein")} />
            </div>
            <div className="row between">
              <Stat value={`${tg.carbs_g} g`} label={t("today.carbs")} />
              <Stat value={`${tg.fat_g} g`} label={t("today.fat")} />
              <Stat value={fmt(tg.bmr)} label={t("today.bmr")} />
            </div>
            {goalDate && (
              <p className="m-0 text-center">
                {t("today.goalReached", { date: goalDate, weeks: Math.round(preview.weeks_to_goal!) })}
              </p>
            )}
            {tg.floored && <p className="muted text-small m-0">{t("today.floored")}</p>}
            {draft.kcal_target_override != null && <p className="muted text-small m-0">{t("today.overrideActive")}</p>}
            <p className="muted text-small m-0">{t("today.autoUpdates")}</p>
          </div>
        ) : (
          <p className="muted m-0">{t("today.calcIncomplete")}</p>
        )}
      </Card>

      <Card className="mt-4 col">
        <div className="row between wrap">
          <h3 className="m-0">{t("today.splitTitle")}</h3>
          {!sameSplit(split, DEFAULT_MEAL_SPLIT) && (
            <Button variant="ghost" size="sm" onClick={() => setSplit(DEFAULT_MEAL_SPLIT)}>{t("today.splitReset")}</Button>
          )}
        </div>
        <p className="muted text-small m-0">{t("today.splitExplain")}</p>
        {SLOTS.map((s) => {
          const kcal = tg ? splitKcal(tg.kcal, split)[s] : null;
          return (
            <div key={s} className="split-row">
              <span className="split-name">{t(`today.slot.${s}`)}</span>
              <Slider min={0} max={100} step={1} value={split[s]}
                className="split-slider" onChange={(v) => setSplit((cur) => rebalance(cur, s, v))}
                aria-label={t(`today.slot.${s}`)} aria-valuetext={`${split[s]} %`} />
              <span className="split-value">
                {kcal != null ? t("today.splitValue", { pct: split[s], kcal: fmt(kcal) }) : t("today.splitPct", { pct: split[s] })}
              </span>
            </div>
          );
        })}
      </Card>

      <Card className="mt-4 col">
        <div className="row between wrap">
          <h3 className="m-0">{t("today.paceSettings")}</h3>
          <Tabs
            value={pace.enabled ? "on" : "off"}
            onChange={(v) => setPace((p) => ({ ...p, enabled: v === "on" }))}
            options={[{ value: "off", label: t("today.paceOff") }, { value: "on", label: t("today.paceOnLabel") }]}
          />
        </div>
        <p className="muted text-small m-0">{t("today.paceExplain")}</p>
        {pace.enabled && (
          <div className="form-grid">
            {(["day", "breakfast", "lunch", "dinner"] as const).map((k) => (
              <Field key={k} className="field-col">
                {t(`today.paceTimes.${k}`)}
                <div className="row-2">
                  <Input type="time" value={pace[`${k}_start`]} onChange={setTime(`${k}_start`)}
                    aria-label={`${t(`today.paceTimes.${k}`)} ${t("today.paceFrom")}`} />
                  <span className="muted">–</span>
                  <Input type="time" value={pace[`${k}_end`]} onChange={setTime(`${k}_end`)}
                    aria-label={`${t(`today.paceTimes.${k}`)} ${t("today.paceTo")}`} />
                </div>
              </Field>
            ))}
          </div>
        )}
        {pace.enabled && !paceValid(pace) && <p className="text-small m-0">{t("today.paceInvalid")}</p>}
      </Card>

      <div className="row mt-4">
        <Button variant="ghost" className="ml-auto" onClick={onClose}>{t("common.cancel")}</Button>
        <Button variant="primary" disabled={saving || (pace.enabled && !paceValid(pace))} onClick={save}>
          {saving ? t("common.saving") : t("common.save")}
        </Button>
      </div>
    </Modal>
  );
}
