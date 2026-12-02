import { useState } from "react";
import { useTranslation } from "react-i18next";
import { X } from "lucide-react";
import type { DraftItem, FoodDraft, MealSlot } from "../api";
import { foodName, gramsFor, sumTotals, totalsFor } from "../lib/servings";
import { SLOTS } from "./FoodDetail";
import PortionPicker from "./PortionPicker";
import { MacroSummary } from "./TodayCharts";
import { Button, IconButton, List, ListRow, Pill, Select } from "./ui";

// Propose -> accept: the AI's itemised guess, each food with its own amount and
// unit, all editable before anything is saved.
export default function FoodDraftReview({
  draft, busy, onSave,
}: {
  draft: FoodDraft;
  busy: boolean;
  onSave: (items: DraftItem[], slot: MealSlot) => void;
}) {
  const { t, i18n } = useTranslation();
  const [slot, setSlot] = useState<MealSlot>(draft.slot);
  const [items, setItems] = useState<DraftItem[]>(draft.items);
  const totals = sumTotals(items.map((it) => totalsFor(it.food, gramsFor(it.food, it.amount, it.unit))));

  return (
    <div className="col">
      <p className="muted m-0">{draft.title}</p>
      <List>
        {items.map((it, i) => {
          const kcal = totalsFor(it.food, gramsFor(it.food, it.amount, it.unit)).kcal;
          return (
            <ListRow key={i} className="items-start">
              <div className="col-2 flex-1">
                <div className="row-2">
                  <span className="list-row-title flex-1">{foodName(it.food, i18n.language)}</span>
                  {it.food.estimated && (
                    <Pill variant="warm" title={t("today.estimatedHint")}>{t("today.estimated")}</Pill>
                  )}
                  <span className="kcal-figure">{Math.round(kcal)} kcal</span>
                </div>
                <PortionPicker
                  compact
                  food={it.food}
                  amount={it.amount}
                  unit={it.unit}
                  onChange={(amount, unit) =>
                    setItems((xs) => xs.map((x, j) => (j === i ? { ...x, amount, unit } : x)))}
                />
              </div>
              <IconButton onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))} aria-label={t("today.removeItem")}>
                <X size={16} />
              </IconButton>
            </ListRow>
          );
        })}
      </List>

      <MacroSummary totals={totals} />

      <Select
        value={slot}
        onChange={(v) => setSlot(v as MealSlot)}
        options={SLOTS.map((s) => ({ value: s, label: t(`today.slot.${s}`) }))}
        aria-label={t("today.meal")}
      />
      <Button variant="primary" block disabled={busy || items.length === 0} onClick={() => onSave(items, slot)}>
        {busy ? t("common.saving") : t("today.addAll", { count: items.length })}
      </Button>
    </div>
  );
}
