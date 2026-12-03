import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Pencil, Trash2 } from "lucide-react";
import {
  deleteFavorite, deleteFoodEntry, fetchFavorites, saveFavorite, updateFoodEntry,
  type FoodEntry, type MealSlot,
} from "../api";
import EditFoodForm from "./EditFoodForm";
import FoodDetail, { SLOTS } from "./FoodDetail";
import { Button, ErrorBanner, Modal, Select } from "./ui";

// Change a logged food's amount, unit or meal, or remove it. Entries from the
// first release (no food snapshot) can only move meal or be deleted.
export default function EditFoodEntry({
  entry, onClose, onChanged,
}: {
  entry: FoodEntry;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [favorite, setFavorite] = useState(false);
  const [slot, setSlot] = useState<MealSlot>(entry.slot);
  const [editingFood, setEditingFood] = useState(false);
  const food = entry.food;

  useEffect(() => {
    if (!food) return;
    fetchFavorites().then((fs) => setFavorite(fs.some((h) => h.food.key === food.key))).catch(() => {});
  }, [food]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onChanged();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  async function toggleFavorite(amount: number, unit: string) {
    if (!food) return;
    try {
      if (favorite) await deleteFavorite(food.key);
      else await saveFavorite(food, amount, unit);
      setFavorite(!favorite);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  const remove = () => void run(() => deleteFoodEntry(entry.id));

  return (
    <Modal open onClose={onClose} title={t("today.editTitle")}>
      <ErrorBanner className="mb-3">{error}</ErrorBanner>
      {food && editingFood ? (
        <EditFoodForm food={food} onCancel={() => setEditingFood(false)} onDone={() => { onChanged(); onClose(); }} />
      ) : food && entry.amount != null && entry.unit ? (
        <>
        <FoodDetail
          food={food}
          amount={entry.amount}
          unit={entry.unit}
          slot={entry.slot}
          favorite={favorite}
          onToggleFavorite={(a, u) => void toggleFavorite(a, u)}
          submitLabel={t("common.save")}
          busy={busy}
          onSubmit={(amount, unit, toSlot) => void run(() => updateFoodEntry(entry.id, { amount, unit, slot: toSlot }))}
          onDelete={remove}
        />
        <Button variant="ghost" block className="mt-2" onClick={() => setEditingFood(true)}>
          <Pencil size={16} /><span className="ml-1">{t("today.editFood")}</span>
        </Button>
        </>
      ) : (
        <div className="col">
          <h2 className="m-0">{entry.title}</h2>
          <p className="muted m-0">{Math.round(entry.totals.kcal)} kcal</p>
          <Select
            value={slot}
            onChange={(v) => setSlot(v as MealSlot)}
            options={SLOTS.map((s) => ({ value: s, label: t(`today.slot.${s}`) }))}
            aria-label={t("today.meal")}
          />
          <Button variant="primary" block disabled={busy} onClick={() => void run(() => updateFoodEntry(entry.id, { slot }))}>
            {t("common.save")}
          </Button>
          <Button variant="danger" block disabled={busy} onClick={remove}>
            <Trash2 size={16} /><span className="ml-1">{t("today.deleteEntry")}</span>
          </Button>
        </div>
      )}
    </Modal>
  );
}
