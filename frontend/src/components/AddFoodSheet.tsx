import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Barcode, Camera, Clock, Flame, Heart, PackagePlus, Plus, Sparkles, X } from "lucide-react";
import {
  deleteFavorite, fetchFavorites, fetchRecentFoods, logFoods, lookupBarcode, parseFood, saveFavorite,
  searchFoods, type DraftItem, type EntrySource, type Food, type FoodDraft, type FoodHit, type MealSlot,
} from "../api";
import { foodName, formatPortion, gramsFor, totalsFor } from "../lib/servings";
import BarcodeScanner from "./BarcodeScanner";
import CustomFoodForm from "./CustomFoodForm";
import FoodDetail from "./FoodDetail";
import FoodDraftReview from "./FoodDraftReview";
import {
  Button, Empty, ErrorBanner, IconButton, Input, List, ListRow, ListRowText, Modal, SearchField, Tabs,
  Textarea, Toast,
} from "./ui";

type Step =
  | { kind: "browse" }
  | { kind: "detail"; hit: FoodHit; source: EntrySource }
  | { kind: "ai" }
  | { kind: "draft"; draft: FoodDraft; source: EntrySource }
  | { kind: "scan" }
  | { kind: "notFound"; code: string }
  | { kind: "custom"; barcode?: string; name?: string }
  | { kind: "quick" };

function PhotoPreview({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url ? <img src={url} alt="" /> : null;
}

// Lifesum-style "add to meal": search (own history first), recents and
// favourites, barcode, AI from text/photo, and quick kcal. Stays open after an
// add so a whole meal can be logged in one go.
export default function AddFoodSheet({
  date, slot, onClose, onLogged,
}: {
  date: string;
  slot: MealSlot;
  onClose: () => void;
  onLogged: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [step, setStep] = useState<Step>({ kind: "browse" });
  const [q, setQ] = useState("");
  const [tab, setTab] = useState<"recent" | "favorites">("recent");
  const [results, setResults] = useState<FoodHit[] | null>(null);
  const [recent, setRecent] = useState<FoodHit[] | null>(null);
  const [favorites, setFavorites] = useState<FoodHit[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [quickKcal, setQuickKcal] = useState("");
  const [quickName, setQuickName] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const mealLabel = t(`today.slot.${slot}`);
  const clearToast = useCallback(() => setToast(null), []);

  const loadLists = useCallback(() => {
    fetchRecentFoods().then(setRecent).catch(() => setRecent([]));
    fetchFavorites().then(setFavorites).catch(() => setFavorites([]));
  }, []);
  useEffect(loadLists, [loadLists]);

  useEffect(() => {
    const query = q.trim();
    if (!query) {
      setResults(null);
      return;
    }
    const ctrl = new AbortController();
    const id = window.setTimeout(() => {
      searchFoods(query, ctrl.signal)
        .then(setResults)
        .catch((e) => { if (!ctrl.signal.aborted) setError(e instanceof Error ? e.message : String(e)); });
    }, 220);
    return () => { window.clearTimeout(id); ctrl.abort(); };
  }, [q]);

  const favKeys = new Set((favorites ?? []).map((h) => h.food.key));
  const backToBrowse = () => { setStep({ kind: "browse" }); setError(null); };

  async function log(items: DraftItem[], source: EntrySource, toSlot: MealSlot = slot) {
    setBusy(true);
    setError(null);
    try {
      await logFoods({ eaten_on: date, slot: toSlot, source, foods: items });
      const meal = t(`today.slot.${toSlot}`);
      setToast(items.length === 1
        ? t("today.addedOne", { name: foodName(items[0].food, lang), meal })
        : t("today.addedMany", { count: items.length, meal }));
      onLogged();
      loadLists();
      setQ("");
      setText("");
      setPhotos([]);
      setStep({ kind: "browse" });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function toggleFavorite(food: Food, amount: number, unit: string) {
    try {
      if (favKeys.has(food.key)) {
        await deleteFavorite(food.key);
      } else {
        await saveFavorite(food, amount, unit);
      }
      setFavorites(await fetchFavorites());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function parse() {
    setBusy(true);
    setError(null);
    try {
      const draft = await parseFood(text, photos, slot);
      setStep({ kind: "draft", draft, source: photos.length ? "photo" : "text" });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onBarcode(code: string) {
    setBusy(true);
    setError(null);
    try {
      const hit = await lookupBarcode(code);
      setStep(hit ? { kind: "detail", hit, source: "barcode" } : { kind: "notFound", code });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setStep({ kind: "browse" });
    } finally {
      setBusy(false);
    }
  }

  async function saveQuick() {
    const kcal = Number(quickKcal.replace(",", "."));
    if (!(kcal > 0)) return;
    setBusy(true);
    try {
      await logFoods({
        eaten_on: date, slot, source: "manual",
        title: quickName.trim() || t("today.quickAddTitle"),
        manual: { kcal, protein_g: 0, carbs_g: 0, fat_g: 0 },
      });
      setToast(t("today.addedOne", { name: `${kcal} kcal`, meal: mealLabel }));
      onLogged();
      setQuickKcal("");
      setQuickName("");
      setStep({ kind: "browse" });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  function hitRow(h: FoodHit) {
    const kcal = totalsFor(h.food, gramsFor(h.food, h.amount, h.unit)).kcal;
    const sub = [formatPortion(h.food, h.amount, h.unit, lang), `${Math.round(kcal)} kcal`, h.food.brand]
      .filter(Boolean).join(" · ");
    return (
      <ListRow key={h.food.key} onClick={() => setStep({ kind: "detail", hit: h, source: "search" })}>
        {h.recent && <Clock size={14} className="muted" aria-label={t("today.recent")} />}
        <ListRowText title={foodName(h.food, lang)} subtitle={sub} />
        <IconButton
          className="icon-btn-add"
          aria-label={t("today.quickAddFood", { name: foodName(h.food, lang) })}
          disabled={busy}
          onClick={(e) => {
            e.stopPropagation();
            void log([{ food: h.food, amount: h.amount, unit: h.unit }], "search");
          }}
        >
          <Plus size={18} />
        </IconButton>
      </ListRow>
    );
  }

  const searching = q.trim() !== "";
  const browseList = searching ? results : tab === "recent" ? recent : favorites;
  const emptyText = searching
    ? t("today.noResults")
    : tab === "recent" ? t("today.noRecent") : t("today.noFavorites");

  const titles: Record<Step["kind"], string> = {
    browse: t("today.addTo", { meal: mealLabel }),
    detail: t("today.addTo", { meal: mealLabel }),
    ai: t("today.describeTitle"),
    draft: t("today.reviewTitle"),
    scan: t("today.scanTitle"),
    notFound: t("today.scanTitle"),
    custom: t("today.customTitle"),
    quick: t("today.quickAddTitle"),
  };

  return (
    <Modal
      open
      variant="sheet"
      onClose={onClose}
      title={titles[step.kind]}
      onBack={step.kind === "browse" ? undefined : backToBrowse}
      backLabel={t("today.back")}
    >
      <ErrorBanner className="mb-3">{error}</ErrorBanner>

      {step.kind === "browse" && (
        <div className="col">
          <SearchField
            autoFocus
            value={q}
            onChange={setQ}
            placeholder={t("today.searchPlaceholder")}
            clearLabel={t("today.clearSearch")}
            aria-label={t("today.searchPlaceholder")}
            trailing={
              <button type="button" className="search-field-btn" onClick={() => setStep({ kind: "scan" })}
                aria-label={t("today.scanTitle")}>
                <Barcode size={20} />
              </button>
            }
          />
          <div className="action-row">
            <Button size="sm" onClick={() => setStep({ kind: "ai" })}>
              <Sparkles size={16} /><span className="ml-1">{t("today.describeAi")}</span>
            </Button>
            <Button size="sm" onClick={() => { setStep({ kind: "ai" }); fileRef.current?.click(); }}>
              <Camera size={16} /><span className="ml-1">{t("today.photo")}</span>
            </Button>
            <Button size="sm" onClick={() => setStep({ kind: "quick" })}>
              <Flame size={16} /><span className="ml-1">{t("today.quickKcal")}</span>
            </Button>
          </div>

          {!searching && (
            <Tabs
              value={tab}
              onChange={(v) => setTab(v as "recent" | "favorites")}
              options={[
                { value: "recent", label: <><Clock size={14} /><span className="ml-1">{t("today.recent")}</span></> },
                { value: "favorites", label: <><Heart size={14} /><span className="ml-1">{t("today.favorites")}</span></> },
              ]}
            />
          )}

          {browseList && browseList.length > 0 && <List>{browseList.map(hitRow)}</List>}
          {browseList && browseList.length === 0 && (
            <Empty>
              <p className="m-0">{emptyText}</p>
              {searching && (
                <div className="row-2 wrap mt-3 justify-center">
                  <Button size="sm" onClick={() => { setText(q); setStep({ kind: "ai" }); }}>
                    <Sparkles size={16} /><span className="ml-1">{t("today.describeQuery", { q })}</span>
                  </Button>
                  <Button size="sm" onClick={() => setStep({ kind: "custom", name: q.trim() })}>
                    <PackagePlus size={16} /><span className="ml-1">{t("today.createProduct")}</span>
                  </Button>
                </div>
              )}
            </Empty>
          )}
          <p className="muted text-small text-center m-0">{t("today.attribution")}</p>
        </div>
      )}

      {step.kind === "detail" && (
        <FoodDetail
          key={step.hit.food.key}
          food={step.hit.food}
          amount={step.hit.amount}
          unit={step.hit.unit}
          slot={slot}
          favorite={favKeys.has(step.hit.food.key)}
          onToggleFavorite={(a, u) => void toggleFavorite(step.hit.food, a, u)}
          submitLabel={t("today.add")}
          busy={busy}
          onSubmit={(amount, unit, toSlot) =>
            void log([{ food: step.hit.food, amount, unit }], step.source, toSlot)}
        />
      )}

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
      {step.kind === "ai" && (
        <div className="col">
          <Textarea
            rows={3}
            autoFocus
            value={text}
            placeholder={t("today.logPlaceholder")}
            onChange={(e) => setText(e.target.value)}
          />
          {photos.length > 0 && (
            <div className="row-2">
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
          <div className="row-2">
            <Button variant="ghost" onClick={() => fileRef.current?.click()} disabled={photos.length >= 3}>
              <Camera size={16} /><span className="ml-1">{t("today.addPhoto")}</span>
            </Button>
            <Button
              variant="primary"
              className="ml-auto"
              disabled={busy || (!text.trim() && photos.length === 0)}
              onClick={() => void parse()}
            >
              <Sparkles size={16} />
              <span className="ml-1">{busy ? t("today.thinking") : t("today.logIt")}</span>
            </Button>
          </div>
          <p className="muted text-small m-0">{t("today.aiHint")}</p>
        </div>
      )}

      {step.kind === "draft" && (
        <FoodDraftReview
          draft={step.draft}
          busy={busy}
          onSave={(items, toSlot) => void log(items, step.source, toSlot)}
        />
      )}

      {step.kind === "scan" && (busy
        ? <p className="muted text-center">{t("today.lookingUp")}</p>
        : <BarcodeScanner onDetected={(code) => void onBarcode(code)} />)}

      {step.kind === "notFound" && (
        <div className="col">
          <p className="m-0">{t("today.barcodeNotFound", { code: step.code })}</p>
          <Button variant="primary" onClick={() => setStep({ kind: "custom", barcode: step.code })}>
            <PackagePlus size={16} /><span className="ml-1">{t("today.createProduct")}</span>
          </Button>
          <Button onClick={() => setStep({ kind: "ai" })}>
            <Sparkles size={16} /><span className="ml-1">{t("today.describeAi")}</span>
          </Button>
          <Button variant="ghost" onClick={() => setStep({ kind: "scan" })}>
            <Barcode size={16} /><span className="ml-1">{t("today.scanAgain")}</span>
          </Button>
        </div>
      )}

      {step.kind === "custom" && (
        <CustomFoodForm
          barcode={step.barcode}
          initialName={step.name}
          onCreated={(hit) => setStep({ kind: "detail", hit, source: step.barcode ? "barcode" : "search" })}
        />
      )}

      {step.kind === "quick" && (
        <div className="col">
          <Input
            numeric
            inputMode="decimal"
            autoFocus
            value={quickKcal}
            onChange={(e) => setQuickKcal(e.target.value)}
            placeholder={t("today.kcal")}
            aria-label={t("today.kcal")}
          />
          <Input
            value={quickName}
            onChange={(e) => setQuickName(e.target.value)}
            placeholder={t("today.quickNamePlaceholder")}
            aria-label={t("today.title")}
          />
          <Button variant="primary" block disabled={busy || !(Number(quickKcal.replace(",", ".")) > 0)}
            onClick={() => void saveQuick()}>
            {t("today.add")}
          </Button>
        </div>
      )}

      <Toast message={toast} onDone={clearToast} />
    </Modal>
  );
}
