import { useState } from "react";
import { useTranslation } from "react-i18next";
import { createCustomFood, type FoodHit } from "../api";
import { Button, ErrorBanner, Field, Input, Tabs } from "./ui";

const num = (s: string): number | undefined => {
  const n = Number(s.replace(",", "."));
  return s.trim() === "" || Number.isNaN(n) ? undefined : n;
};

// Type a product in from its package label (Lifesum's "create food"): used
// when a barcode isn't in Open Food Facts or a search finds nothing. Saved
// under the barcode when there is one, so the next scan finds it.
export default function CustomFoodForm({
  barcode, initialName = "", onCreated,
}: {
  barcode?: string;
  initialName?: string;
  onCreated: (hit: FoodHit) => void;
}) {
  const { t } = useTranslation();
  const [kind, setKind] = useState<"food" | "drink">("food");
  const [name, setName] = useState(initialName);
  const [brand, setBrand] = useState("");
  const [kcal, setKcal] = useState("");
  const [protein, setProtein] = useState("");
  const [carbs, setCarbs] = useState("");
  const [fat, setFat] = useState("");
  const [pack, setPack] = useState("");
  const [portion, setPortion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const liquid = kind === "drink";
  const per = liquid ? t("today.per100ml") : t("today.per100g");
  const unit = liquid ? "ml" : "g";
  const kcalNum = num(kcal);
  const packNum = num(pack);
  const valid = name.trim() !== "" && kcalNum !== undefined && kcalNum <= 950;

  async function save() {
    if (!valid) return;
    setBusy(true);
    setError(null);
    try {
      onCreated(await createCustomFood({
        barcode,
        name: name.trim(),
        brand: brand.trim() || undefined,
        kcal: kcalNum!,
        protein_g: num(protein) ?? 0,
        carbs_g: num(carbs) ?? 0,
        fat_g: num(fat) ?? 0,
        package_g: packNum,
        serving_g: num(portion),
        liquid,
      }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <div className="col">
      <ErrorBanner>{error}</ErrorBanner>
      <p className="muted m-0">{t("today.customHint")}</p>
      <Tabs
        value={kind}
        onChange={(v) => setKind(v as "food" | "drink")}
        options={[{ value: "food", label: t("today.kindFood") }, { value: "drink", label: t("today.kindDrink") }]}
      />
      <Field className="field-col">
        {t("today.title")}
        <Input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
      </Field>
      <Field className="field-col">
        {t("today.brandOptional")}
        <Input value={brand} onChange={(e) => setBrand(e.target.value)} />
      </Field>

      <h4 className="m-0">{per}</h4>
      <div className="form-grid">
        <Field className="field-col">
          {t("today.kcal")}
          <Input numeric inputMode="decimal" value={kcal} onChange={(e) => setKcal(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.protein")} (g)
          <Input numeric inputMode="decimal" value={protein} onChange={(e) => setProtein(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.carbs")} (g)
          <Input numeric inputMode="decimal" value={carbs} onChange={(e) => setCarbs(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.fat")} (g)
          <Input numeric inputMode="decimal" value={fat} onChange={(e) => setFat(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.packageSize", { unit })}
          <Input numeric inputMode="decimal" value={pack} onChange={(e) => setPack(e.target.value)} />
        </Field>
        <Field className="field-col">
          {t("today.portionSize", { unit })}
          <Input numeric inputMode="decimal" value={portion} onChange={(e) => setPortion(e.target.value)} />
        </Field>
      </div>

      {kcalNum !== undefined && packNum !== undefined && (
        <p className="m-0">{t("today.wholePackKcal", { kcal: Math.round((kcalNum * packNum) / 100) })}</p>
      )}
      {barcode && <p className="muted text-small m-0">{t("today.savedUnderBarcode", { code: barcode })}</p>}

      <Button variant="primary" block disabled={busy || !valid} onClick={() => void save()}>
        {busy ? t("common.saving") : t("today.saveProduct")}
      </Button>
    </div>
  );
}
