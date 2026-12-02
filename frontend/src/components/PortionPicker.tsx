import { useTranslation } from "react-i18next";
import type { Food } from "../api";
import { convertAmount, gramsFor, stepFor, totalsFor, unitOptions } from "../lib/servings";
import { Select, Stepper } from "./ui";
import { MacroSummary } from "./TodayCharts";

// Amount + household unit for one food, with the portion's kcal and macros
// updating as you change either. Switching unit keeps the weight about the same.
export default function PortionPicker({
  food, amount, unit, onChange, compact = false,
}: {
  food: Food;
  amount: number;
  unit: string;
  onChange: (amount: number, unit: string) => void;
  compact?: boolean;
}) {
  const { t, i18n } = useTranslation();
  const grams = gramsFor(food, amount, unit);
  return (
    <div className="col-2">
      <div className="row-2">
        <Stepper
          value={amount}
          step={stepFor(unit)}
          onChange={(a) => onChange(a, unit)}
          decreaseLabel={t("today.less")}
          increaseLabel={t("today.more")}
          aria-label={t("today.amount")}
        />
        <Select
          className="flex-1"
          value={unit}
          options={unitOptions(food, i18n.language)}
          onChange={(u) => onChange(convertAmount(food, amount, unit, u), u)}
          aria-label={t("today.unit")}
        />
      </div>
      {!compact && <MacroSummary totals={totalsFor(food, grams)} />}
    </div>
  );
}
