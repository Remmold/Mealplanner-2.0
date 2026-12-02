import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Heart, Trash2 } from "lucide-react";
import type { Food, MealSlot } from "../api";
import { foodName, formatNumber } from "../lib/servings";
import PortionPicker from "./PortionPicker";
import { Button, IconButton, Pill, Select } from "./ui";

export const SLOTS: MealSlot[] = ["breakfast", "lunch", "dinner", "snack"];

export function sourceKey(food: Food): "slv" | "off" | "custom" | "ai" {
  if (food.key.startsWith("slv:")) return "slv";
  if (food.key.startsWith("off:")) return "off";
  if (food.key.startsWith("custom:")) return "custom";
  return "ai";
}

// One food: portion, meal, favourite, and the add/save action. Used both for
// adding (from search, recents, favourites, barcode) and editing a logged food.
export default function FoodDetail({
  food, amount: initialAmount, unit: initialUnit, slot: initialSlot,
  favorite, onToggleFavorite, submitLabel, busy, onSubmit, onDelete,
}: {
  food: Food;
  amount: number;
  unit: string;
  slot: MealSlot;
  favorite: boolean;
  onToggleFavorite: (amount: number, unit: string) => void;
  submitLabel: string;
  busy: boolean;
  onSubmit: (amount: number, unit: string, slot: MealSlot) => void;
  onDelete?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [amount, setAmount] = useState(initialAmount);
  const [unit, setUnit] = useState(initialUnit);
  const [slot, setSlot] = useState<MealSlot>(initialSlot);
  const p = food.per100;
  const subtitle = [food.brand, food.official_name].filter(Boolean).join(" · ");

  return (
    <div className="col">
      <div className="row items-start">
        <div className="flex-1">
          <h2 className="m-0">{foodName(food, lang)}</h2>
          {subtitle && <p className="muted m-0">{subtitle}</p>}
          {food.estimated && (
            <Pill variant="warm" className="mt-2" title={t("today.estimatedHint")}>{t("today.estimated")}</Pill>
          )}
        </div>
        <IconButton
          onClick={() => onToggleFavorite(amount, unit)}
          aria-label={favorite ? t("today.unfavorite") : t("today.favorite")}
          aria-pressed={favorite}
          className={favorite ? "icon-btn-on" : undefined}
        >
          <Heart size={20} fill={favorite ? "currentColor" : "none"} />
        </IconButton>
      </div>

      <PortionPicker food={food} amount={amount} unit={unit} onChange={(a, u) => { setAmount(a); setUnit(u); }} />

      <Select
        value={slot}
        onChange={(v) => setSlot(v as MealSlot)}
        options={SLOTS.map((s) => ({ value: s, label: t(`today.slot.${s}`) }))}
        aria-label={t("today.meal")}
      />

      <p className="muted m-0 text-small">
        {t("today.per100", {
          kcal: formatNumber(p.kcal, lang),
          protein: formatNumber(p.protein_g, lang),
          carbs: formatNumber(p.carbs_g, lang),
          fat: formatNumber(p.fat_g, lang),
        })}
        {" · "}
        {t(`today.source.${sourceKey(food)}`)}
      </p>

      <Button variant="primary" block disabled={busy || !(amount > 0)} onClick={() => onSubmit(amount, unit, slot)}>
        {submitLabel}
      </Button>
      {onDelete && (
        <Button variant="danger" block disabled={busy} onClick={onDelete}>
          <Trash2 size={16} /><span className="ml-1">{t("today.deleteEntry")}</span>
        </Button>
      )}
    </div>
  );
}
