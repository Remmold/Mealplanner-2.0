import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus, X } from "lucide-react";
import { itemTotals, type FoodDraft, type FoodItem, type MealSlot } from "../api";
import { Button, IconButton, Input, Modal, Pill, Select } from "./ui";

const SLOTS: MealSlot[] = ["breakfast", "lunch", "dinner", "snack"];

// Propose -> accept: the AI's itemised guess is fully editable before saving.
// Changing grams rescales from the item's per-100 g values, so the totals the
// user sees are exactly what the server will recompute.
export default function FoodDraftReview({
  draft,
  saving,
  onSave,
  onClose,
}: {
  draft: FoodDraft;
  saving: boolean;
  onSave: (d: FoodDraft) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [title, setTitle] = useState(draft.title);
  const [slot, setSlot] = useState<MealSlot>(draft.slot);
  const [items, setItems] = useState<FoodItem[]>(draft.items);
  const totals = itemTotals(items);

  function patch(i: number, p: Partial<FoodItem>) {
    setItems((xs) => xs.map((x, j) => (j === i ? { ...x, ...p } : x)));
  }

  function setKcalPer100(i: number, kcal: number) {
    setItems((xs) => xs.map((x, j) => (j === i
      ? { ...x, fdc_id: null, estimated: true, per100: { ...x.per100, kcal } }
      : x)));
  }

  function addItem() {
    setItems((xs) => [...xs, {
      name: t("today.newItem"), grams: 100, fdc_id: null, estimated: true,
      per100: { kcal: 100, protein_g: 0, carbs_g: 0, fat_g: 0 },
    }]);
  }

  return (
    <Modal open onClose={onClose} title={t("today.reviewTitle")}>
      <div className="row mb-3">
        <Input className="flex-1" value={title} onChange={(e) => setTitle(e.target.value)} aria-label={t("today.title")} />
        <Select
          value={slot}
          onChange={(v) => setSlot(v as MealSlot)}
          options={SLOTS.map((s) => ({ value: s, label: t(`today.slot.${s}`) }))}
          aria-label={t("today.slot.snack")}
        />
      </div>

      <div className="draft-items">
        {items.map((it, i) => (
          <div key={i} className="draft-item">
            <Input
              className="flex-1"
              value={it.name}
              onChange={(e) => patch(i, { name: e.target.value })}
              aria-label={t("today.title")}
            />
            <Input
              numeric
             
              type="number"
              min={0}
              value={it.grams}
              onChange={(e) => patch(i, { grams: Math.max(0, Number(e.target.value) || 0) })}
              aria-label={t("today.grams")}
            />
            <span className="muted">{t("today.grams")}</span>
            {it.estimated ? (
              <Input
                numeric
               
                type="number"
                min={0}
                value={Math.round(it.per100.kcal)}
                onChange={(e) => setKcalPer100(i, Math.max(0, Number(e.target.value) || 0))}
                aria-label={t("today.kcalPer100")}
                title={t("today.kcalPer100")}
              />
            ) : null}
            <span className="draft-kcal">{Math.round((it.per100.kcal * it.grams) / 100)} kcal</span>
            {it.estimated && <Pill variant="warm" title={t("today.estimatedHint")}>{t("today.estimated")}</Pill>}
            <IconButton onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))} aria-label={t("today.removeItem")}>
              <X size={16} />
            </IconButton>
          </div>
        ))}
      </div>

      <Button variant="ghost" size="sm" className="mt-2" onClick={addItem}>
        <Plus size={14} /><span className="ml-1">{t("today.addItem")}</span>
      </Button>

      <div className="row mt-4">
        <span className="draft-total">
          {t("today.total")}: {Math.round(totals.kcal)} kcal
        </span>
        <span className="muted">
          P {Math.round(totals.protein_g)} · K {Math.round(totals.carbs_g)} · F {Math.round(totals.fat_g)} g
        </span>
        <Button
          variant="primary"
          className="ml-auto"
          disabled={saving || items.length === 0 || !title.trim()}
          onClick={() => onSave({ title: title.trim(), slot, items })}
        >
          {saving ? t("common.saving") : t("today.saveEntry")}
        </Button>
      </div>
    </Modal>
  );
}
