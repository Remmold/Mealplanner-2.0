import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Camera, ChevronLeft, ChevronRight, Sparkles, Target, Trash2, X } from "lucide-react";
import {
  deleteFoodEntry, fetchBodyProfile, fetchDay, fetchWeights, parseFood, saveFoodEntry, saveWeight,
  type BodyProfileOut, type DayLog, type FoodDraft, type MealSlot, type WeightPoint,
} from "../api";
import { Button, Card, Empty, ErrorBanner, IconButton, Input, Modal, Select, Textarea } from "./ui";
import { CalorieRing, MacroBars, WeightChart } from "./TodayCharts";
import FoodDraftReview from "./FoodDraftReview";
import GoalForm from "./GoalForm";

const SLOTS: MealSlot[] = ["breakfast", "lunch", "dinner", "snack"];

// sv-SE formats as YYYY-MM-DD in the user's local timezone.
const isoLocal = (d: Date) => d.toLocaleDateString("sv-SE");

function shiftDay(iso: string, delta: number): string {
  const d = new Date(`${iso}T12:00:00`);
  d.setDate(d.getDate() + delta);
  return isoLocal(d);
}

function slotForNow(): MealSlot {
  const h = new Date().getHours();
  if (h < 10) return "breakfast";
  if (h < 14) return "lunch";
  if (h >= 17 && h < 21) return "dinner";
  return "snack";
}

function PhotoPreview({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url ? <img src={url} alt="" /> : null;
}

export default function Today() {
  const { t, i18n } = useTranslation();
  const todayIso = isoLocal(new Date());
  const [date, setDate] = useState(todayIso);
  const [day, setDay] = useState<DayLog | null>(null);
  const [profile, setProfile] = useState<BodyProfileOut | null>(null);
  const [weights, setWeights] = useState<WeightPoint[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [text, setText] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [slot, setSlot] = useState<MealSlot>(slotForNow);
  const [parsing, setParsing] = useState(false);
  const [draft, setDraft] = useState<FoodDraft | null>(null);
  const [saving, setSaving] = useState(false);
  const [goalOpen, setGoalOpen] = useState(false);
  const [quickOpen, setQuickOpen] = useState(false);
  const [quickKcal, setQuickKcal] = useState("");
  const [weightInput, setWeightInput] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const reloadDay = useCallback(async () => {
    try {
      setDay(await fetchDay(date));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [date]);

  useEffect(() => { void reloadDay(); }, [reloadDay]);

  useEffect(() => {
    fetchBodyProfile().then(setProfile).catch(() => setProfile(null));
    fetchWeights(90).then(setWeights).catch(() => setWeights([]));
  }, []);

  async function logIt() {
    setParsing(true);
    setError(null);
    try {
      setDraft(await parseFood(text, photos, slot));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setParsing(false);
    }
  }

  async function saveDraft(d: FoodDraft) {
    setSaving(true);
    try {
      await saveFoodEntry({
        eaten_on: date, slot: d.slot, title: d.title,
        source: photos.length ? "photo" : "text", items: d.items,
      });
      setDraft(null);
      setText("");
      setPhotos([]);
      await reloadDay();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  async function saveQuick() {
    const kcal = Number(quickKcal);
    if (!kcal) return;
    await saveFoodEntry({
      eaten_on: date, slot, title: t("today.quickAddTitle"), source: "manual", items: [],
      manual: { kcal, protein_g: 0, carbs_g: 0, fat_g: 0 },
    });
    setQuickOpen(false);
    setQuickKcal("");
    await reloadDay();
  }

  async function removeEntry(id: string) {
    await deleteFoodEntry(id);
    await reloadDay();
  }

  async function logWeight() {
    const w = Number(weightInput);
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
    <div className="today">
      <div className="hero today-hero">
        <div className="row">
          <IconButton onClick={() => setDate(shiftDay(date, -1))} aria-label={t("today.prevDay")}>
            <ChevronLeft size={20} />
          </IconButton>
          <div className="flex-1 text-center">
            <h1 className="m-0">{date === todayIso ? t("today.heading") : dateLabel}</h1>
            {date === todayIso && <p className="muted m-0">{dateLabel}</p>}
          </div>
          <IconButton
            onClick={() => setDate(shiftDay(date, 1))}
            disabled={date >= todayIso}
            aria-label={t("today.nextDay")}
          >
            <ChevronRight size={20} />
          </IconButton>
        </div>
        {date !== todayIso && (
          <div className="text-center mt-2">
            <Button variant="ghost" size="sm" onClick={() => setDate(todayIso)}>{t("today.backToToday")}</Button>
          </div>
        )}
      </div>

      <ErrorBanner>{error}</ErrorBanner>

      <Card className="today-summary">
        {targets && day ? (
          <>
            <CalorieRing eaten={day.totals.kcal} target={targets.kcal} />
            <div className="flex-1">
              <p className="muted mb-3">
                {t("today.eatenOfTarget", { eaten: Math.round(day.totals.kcal), target: targets.kcal })}
              </p>
              <MacroBars totals={day.totals} targets={targets} />
            </div>
            <IconButton className="today-goal-btn" onClick={() => setGoalOpen(true)} aria-label={t("today.editGoal")}>
              <Target size={18} />
            </IconButton>
          </>
        ) : (
          <div className="flex-1">
            <h3 className="m-0">{t("today.noTargetTitle")}</h3>
            <p className="muted">{t("today.noTargetBody")}</p>
            <Button variant="primary" onClick={() => setGoalOpen(true)} disabled={!profile}>
              {t("today.setGoal")}
            </Button>
          </div>
        )}
      </Card>

      <Card className="mt-4">
        <Textarea
          rows={2}
          value={text}
          placeholder={t("today.logPlaceholder")}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && (text.trim() || photos.length)) {
              e.preventDefault();
              void logIt();
            }
          }}
        />
        {photos.length > 0 && (
          <div className="row-2 mt-2">
            {photos.map((p, i) => (
              <span key={i} className="photo-thumb">
                <PhotoPreview file={p} />
                <IconButton
                  className="icon-btn-sm photo-thumb-x"
                  onClick={() => setPhotos((xs) => xs.filter((_, j) => j !== i))}
                  aria-label={t("today.removePhoto")}
                >
                  <X size={12} />
                </IconButton>
              </span>
            ))}
          </div>
        )}
        <div className="row mt-3 wrap">
          <Select
            value={slot}
            onChange={(v) => setSlot(v as MealSlot)}
            options={SLOTS.map((s) => ({ value: s, label: t(`today.slot.${s}`) }))}
          />
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            multiple
            hidden
            onChange={(e) => {
              const fs = Array.from(e.target.files ?? []);
              setPhotos((xs) => [...xs, ...fs].slice(0, 3));
              e.target.value = "";
            }}
          />
          <Button variant="ghost" onClick={() => fileRef.current?.click()}>
            <Camera size={16} /><span className="ml-1">{t("today.addPhoto")}</span>
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setQuickOpen(true)}>{t("today.quickAdd")}</Button>
          <Button
            variant="primary"
            className="ml-auto"
            disabled={parsing || (!text.trim() && photos.length === 0)}
            onClick={logIt}
          >
            <Sparkles size={16} />
            <span className="ml-1">{parsing ? t("today.thinking") : t("today.logIt")}</span>
          </Button>
        </div>
      </Card>

      {SLOTS.map((s) => {
        const entries = day?.entries.filter((e) => e.slot === s) ?? [];
        if (!entries.length) return null;
        const kcal = entries.reduce((a, e) => a + e.totals.kcal, 0);
        return (
          <section key={s} className="mt-4">
            <div className="row slot-head">
              <h3 className="m-0">{t(`today.slot.${s}`)}</h3>
              <span className="muted ml-auto">{Math.round(kcal)} kcal</span>
            </div>
            <Card className="food-entries">
              {entries.map((e) => (
                <div key={e.id} className="food-entry">
                  <div className="flex-1">
                    <div className="food-entry-title">{e.title}</div>
                    {e.items.length > 0 && (
                      <div className="muted food-entry-items">
                        {e.items.map((i) => `${i.name} ${Math.round(i.grams)} g`).join(" · ")}
                      </div>
                    )}
                  </div>
                  <span className="food-entry-kcal">{Math.round(e.totals.kcal)} kcal</span>
                  <IconButton onClick={() => removeEntry(e.id)} aria-label={t("today.deleteEntry")}>
                    <Trash2 size={16} />
                  </IconButton>
                </div>
              ))}
            </Card>
          </section>
        );
      })}
      {day && day.entries.length === 0 && <Empty className="mt-4">{t("today.nothingLogged")}</Empty>}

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
            type="number"
            step="0.1"
           
            value={weightInput}
            onChange={(e) => setWeightInput(e.target.value)}
            aria-label={t("today.weightKg")}
          />
          <span className="muted">{t("today.weightKg")}</span>
          <Button size="sm" onClick={logWeight} disabled={!weightInput}>{t("today.logWeight")}</Button>
        </div>
      </Card>

      {draft && (
        <FoodDraftReview draft={draft} saving={saving} onSave={saveDraft} onClose={() => setDraft(null)} />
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

      <Modal open={quickOpen} onClose={() => setQuickOpen(false)} title={t("today.quickAddTitle")}>
        <div className="row">
          <Input
            numeric
            type="number"
            className="flex-1"
            value={quickKcal}
            onChange={(e) => setQuickKcal(e.target.value)}
            aria-label={t("today.kcal")}
          />
          <span className="muted">{t("today.kcal")}</span>
          <Button variant="primary" onClick={saveQuick} disabled={!quickKcal}>{t("common.save")}</Button>
        </div>
      </Modal>
    </div>
  );
}
