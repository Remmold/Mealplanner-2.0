import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  saveBodyProfile, saveWeight,
  type Activity, type BodyProfileOut, type Sex,
} from "../api";
import { Button, ErrorBanner, Field, Input, Modal, Select } from "./ui";

const ACTIVITIES: Activity[] = ["sedentary", "light", "moderate", "active", "very_active"];

const num = (s: string): number | null => (s.trim() === "" ? null : Number(s));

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
  const { t } = useTranslation();
  const [sex, setSex] = useState<Sex>(profile.sex ?? "male");
  const [birthYear, setBirthYear] = useState(String(profile.birth_year ?? ""));
  const [height, setHeight] = useState(String(profile.height_cm ?? ""));
  const [weight, setWeight] = useState(String(profile.current_weight_kg ?? ""));
  const [goal, setGoal] = useState(String(profile.goal_weight_kg ?? ""));
  const [activity, setActivity] = useState<Activity>(profile.activity);
  const [loss, setLoss] = useState(String(profile.weekly_loss_kg));
  const [override, setOverride] = useState(String(profile.kcal_target_override ?? ""));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const w = num(weight);
      if (w !== null && w !== profile.current_weight_kg) await saveWeight(today, w);
      const out = await saveBodyProfile({
        sex,
        birth_year: num(birthYear),
        height_cm: num(height),
        activity,
        goal_weight_kg: num(goal),
        weekly_loss_kg: num(loss) ?? 0.5,
        kcal_target_override: num(override),
      });
      onSaved(out);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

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
          <Input numeric type="number" value={birthYear} onChange={(e) => setBirthYear(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.heightCm")}
          <Input numeric type="number" value={height} onChange={(e) => setHeight(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.currentWeight")}
          <Input numeric type="number" step="0.1" value={weight} onChange={(e) => setWeight(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.goalWeight")}
          <Input numeric type="number" step="0.1" value={goal} onChange={(e) => setGoal(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.weeklyLoss")}
          <Select
            value={loss}
            onChange={setLoss}
            options={["0.25", "0.5", "0.75", "1"].map((v) => ({ value: v, label: v }))}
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
          <Input numeric type="number" value={override} onChange={(e) => setOverride(e.target.value)} />
        </Field>
      </div>

      {profile.targets && (
        <p className="muted mt-3">
          {t("today.targetSummary", { tdee: profile.targets.tdee, kcal: profile.targets.kcal })}
          {profile.targets.floored && <><br />{t("today.floored")}</>}
          {profile.weeks_to_goal !== null && <><br />{t("today.weeksToGoal", { weeks: Math.round(profile.weeks_to_goal) })}</>}
        </p>
      )}

      <div className="row mt-4">
        <Button variant="ghost" className="ml-auto" onClick={onClose}>{t("common.cancel")}</Button>
        <Button variant="primary" disabled={saving} onClick={save}>
          {saving ? t("common.saving") : t("common.save")}
        </Button>
      </div>
    </Modal>
  );
}
