import { useState } from "react";
import { useTranslation } from "react-i18next";
import { editFood, type Food } from "../api";
import { Button, ErrorBanner, Field, Input, Select } from "./ui";

// Units you can add to a food, with sensible starting weights.
const ADDABLE = [
  { unit: "skiva", grams: 30 }, { unit: "st", grams: 50 }, { unit: "bit", grams: 20 },
  { unit: "portion", grams: 300 }, { unit: "forp", grams: 400 }, { unit: "glas", grams: 200 },
  { unit: "kopp", grams: 150 }, { unit: "dl", grams: 100 }, { unit: "msk", grams: 15 }, { unit: "tsk", grams: 5 },
] as const;
type AddableUnit = (typeof ADDABLE)[number]["unit"];

// Rename one of your foods and/or give it a household unit (skiva = 35 g). The
// server rewrites every logged entry and favourite with this food; entries that
// are a whole number of the new unit switch to it. kcal never change.
export default function EditFoodForm({ food, onDone, onCancel }: {
  food: Food;
  onDone: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [name, setName] = useState(food.name);
  const [unit, setUnit] = useState<AddableUnit | "">("");
  const current = food.servings.find((s) => s.unit === unit)?.grams;
  const [grams, setGrams] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const g = Number(grams.replace(",", "."));
  const renamed = name.trim() !== "" && name.trim() !== food.name;
  const ok = (renamed || (unit && g > 0)) && !(unit && !(g > 0));

  function pickUnit(v: string) {
    const u = v as AddableUnit | "";
    setUnit(u);
    const have = food.servings.find((s) => s.unit === u)?.grams;
    setGrams(u ? String(have ?? ADDABLE.find((a) => a.unit === u)?.grams ?? "") : "");
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await editFood(food.key, { name: renamed ? name.trim() : undefined, unit: unit || undefined, grams: unit ? g : undefined });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <div className="col">
      <ErrorBanner>{error}</ErrorBanner>
      <Field className="field-col">
        {t("today.foodName")}
        <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
      </Field>
      <div className="form-grid">
        <Field className="field-col">
          {t("today.addUnit")}
          <Select
            value={unit}
            onChange={pickUnit}
            options={[{ value: "", label: t("today.noNewUnit") },
              ...ADDABLE.map((a) => ({ value: a.unit, label: t(`today.unitName.${a.unit}`) }))]}
          />
        </Field>
        {unit && (
          <Field className="field-col">
            {t("today.gramsPerUnit", { unit: t(`today.unitName.${unit}`) })}
            <Input inputMode="decimal" value={grams} onChange={(e) => setGrams(e.target.value)} />
          </Field>
        )}
      </div>
      {unit && current != null && <p className="muted text-small m-0">{t("today.unitReweigh", { grams: current })}</p>}
      <p className="muted text-small m-0">{t("today.editFoodHint")}</p>
      <div className="row">
        <Button variant="ghost" className="ml-auto" onClick={onCancel}>{t("common.cancel")}</Button>
        <Button variant="primary" disabled={busy || !ok} onClick={() => void save()}>{t("common.save")}</Button>
      </div>
    </div>
  );
}
