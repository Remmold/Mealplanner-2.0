import { useTranslation } from "react-i18next";
import { Plus } from "lucide-react";
import type { FoodEntry, MealSlot } from "../api";
import { foodName, formatPortion } from "../lib/servings";
import { Card, IconButton, List, ListRow, ListRowText } from "./ui";

// One meal of the day: name, kcal vs its budget, a + to add food, and the
// foods logged so far (tap one to change it).
export default function MealCard({
  slot, entries, budget, onAdd, onOpen,
}: {
  slot: MealSlot;
  entries: FoodEntry[];
  budget: number | null;
  onAdd: () => void;
  onOpen: (entry: FoodEntry) => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const kcal = Math.round(entries.reduce((a, e) => a + e.totals.kcal, 0));
  // A 0 kcal budget is a meal the user skips: show what was eaten, no warning.
  const shown = budget ? budget : null;
  const over = shown != null && kcal > shown;
  return (
    <Card className="meal-card">
      <div className="row">
        <div className="flex-1">
          <h3 className="m-0">{t(`today.slot.${slot}`)}</h3>
          <span className={over ? "meal-budget meal-budget-over" : "meal-budget"}>
            {shown != null ? t("today.ofBudget", { kcal, budget: shown }) : `${kcal} kcal`}
          </span>
        </div>
        <IconButton className="icon-btn-add" onClick={onAdd} aria-label={t("today.addTo", { meal: t(`today.slot.${slot}`) })}>
          <Plus size={20} />
        </IconButton>
      </div>
      {entries.length > 0 && (
        <List className="mt-3">
          {entries.map((e) => (
            <ListRow key={e.id} onClick={() => onOpen(e)}>
              <ListRowText
                title={e.food ? foodName(e.food, lang) : e.title}
                subtitle={e.food && e.amount != null && e.unit
                  ? formatPortion(e.food, e.amount, e.unit, lang)
                  : undefined}
              />
              <span className="kcal-figure">{Math.round(e.totals.kcal)} kcal</span>
            </ListRow>
          ))}
        </List>
      )}
    </Card>
  );
}
