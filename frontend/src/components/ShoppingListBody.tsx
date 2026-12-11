import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Check, ChevronDown, Plus, X } from "lucide-react";
import type { ReactNode } from "react";
import {
  addShoppingExtras,
  deleteShoppingExtra,
  fetchShoppingChecks,
  fetchShoppingExtras,
  mealsShoppingList,
  setShoppingCheck,
  setShoppingExtraChecked,
  type ShoppingExtra,
  type ShoppingList,
} from "../api";
import { useEnumLabels } from "../i18n/enums";
import { Button, Empty, ErrorBanner, IconButton, Input, Pill } from "./ui";

const LAST_RANGE_KEY = "mp.shoppingRange";
const EXTRAS = "__extras";
const POLL_MS = 3000;

// A section header that folds its lines when tapped.
function SectionHeader({
  label, count, collapsed, done, onToggle,
}: { label: ReactNode; count: ReactNode; collapsed: boolean; done: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      className={["shop-cat-header", collapsed && "collapsed", done && "done"].filter(Boolean).join(" ")}
      aria-expanded={!collapsed}
      onClick={onToggle}
    >
      <span>{label}</span>
      <span className="shop-cat-count">{count}</span>
      {done && <Check size={14} />}
      <ChevronDown size={16} className="shop-cat-chevron" />
    </button>
  );
}

export interface ShoppingRange { start: string; end: string }

// The range this device last built a list for, so the Handla tab reopens on it.
export function loadLastShoppingRange(): ShoppingRange | null {
  try {
    const r = JSON.parse(localStorage.getItem(LAST_RANGE_KEY) ?? "null");
    return typeof r?.start === "string" && typeof r?.end === "string" ? r : null;
  } catch {
    return null;
  }
}

/**
 * The shopping list for a date range, built from the dinners on the calendar:
 * store sections, ticks, and the week's free-text extras. Rebuilds when the
 * range or `nonce` changes; polls ticks and extras every few seconds while
 * on screen so the household sees each other's ticks in the shop.
 */
export default function ShoppingListBody({
  start,
  end,
  nonce = 0,
  onBusyChange,
}: {
  start: string;
  end: string;
  nonce?: number;
  onBusyChange?: (busy: boolean) => void;
}) {
  const { t } = useTranslation();
  const el = useEnumLabels();
  const [shopping, setShopping] = useState<ShoppingList | null>(null);
  // Line keys ticked off, stored on the server per household and date range.
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [extraName, setExtraName] = useState("");
  const [extraQty, setExtraQty] = useState("");
  const [error, setError] = useState("");
  // Sections folded or opened by hand; the rest fold once every line is ticked.
  const [folded, setFolded] = useState<Record<string, boolean>>({});
  const shopKey = `${start}_${end}`;

  useEffect(() => {
    let cancelled = false;
    onBusyChange?.(true);
    setError("");
    Promise.all([mealsShoppingList(start, end), fetchShoppingChecks(shopKey).catch(() => [])])
      .then(([list, keys]) => {
        if (cancelled) return;
        setShopping(list);
        setChecked(new Set(keys));
        try { localStorage.setItem(LAST_RANGE_KEY, JSON.stringify({ start, end })); } catch { /* ignore */ }
      })
      .catch((e) => {
        if (cancelled) return;
        setShopping(null);
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => { if (!cancelled) onBusyChange?.(false); });
    return () => { cancelled = true; };
  }, [start, end, nonce]);

  // A poll that overlaps one of our own writes may carry the state from before
  // it; dropping such polls keeps a fresh tick from flickering back off.
  const writes = useRef({ pending: 0, gen: 0 });
  async function write<T>(request: Promise<T>): Promise<T> {
    const w = writes.current;
    w.pending++;
    w.gen++;
    try {
      return await request;
    } finally {
      w.pending--;
      w.gen++;
    }
  }

  const ready = !!shopping;
  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    const sync = () => {
      if (document.hidden || writes.current.pending) return;
      const gen = writes.current.gen;
      Promise.all([fetchShoppingChecks(shopKey), fetchShoppingExtras(start, end)])
        .then(([keys, xs]) => {
          if (cancelled || writes.current.gen !== gen) return;
          setChecked(new Set(keys));
          setExtras(() => xs);
        })
        .catch(() => {});
    };
    const id = window.setInterval(sync, POLL_MS);
    // Phones pause timers in the background, so catch up the moment the app is back.
    const onBack = () => { if (!document.hidden) sync(); };
    document.addEventListener("visibilitychange", onBack);
    window.addEventListener("focus", onBack);
    return () => {
      cancelled = true;
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", onBack);
      window.removeEventListener("focus", onBack);
    };
  }, [ready, shopKey]);

  function toggleFold(section: string, collapsed: boolean) {
    setFolded((f) => ({ ...f, [section]: !collapsed }));
  }

  // Ticking the last open line of a section hands it back to auto-fold.
  function releaseFold(section: string) {
    setFolded(({ [section]: _, ...rest }) => rest);
  }

  function toggleChecked(lineKey: string, section: string) {
    const nowChecked = !checked.has(lineKey);
    if (nowChecked) releaseFold(section);
    setChecked((prev) => {
      const next = new Set(prev);
      if (nowChecked) next.add(lineKey);
      else next.delete(lineKey);
      return next;
    });
    write(setShoppingCheck(shopKey, lineKey, nowChecked)).catch((e) => {
      setError(e instanceof Error ? e.message : String(e));
      fetchShoppingChecks(shopKey).then((keys) => setChecked(new Set(keys))).catch(() => {});
    });
  }

  function setExtras(update: (extras: ShoppingExtra[]) => ShoppingExtra[]) {
    setShopping((prev) => (prev ? { ...prev, extras: update(prev.extras ?? []) } : prev));
  }

  function toggleExtraChecked(extra: ShoppingExtra) {
    const nowChecked = !extra.checked;
    if (nowChecked) releaseFold(EXTRAS);
    setExtras((xs) => xs.map((x) => (x.id === extra.id ? { ...x, checked: nowChecked } : x)));
    write(setShoppingExtraChecked(extra.id, nowChecked)).catch((e) => {
      setError(e instanceof Error ? e.message : String(e));
      setExtras((xs) => xs.map((x) => (x.id === extra.id ? { ...x, checked: !nowChecked } : x)));
    });
  }

  async function removeExtra(extra: ShoppingExtra) {
    try {
      await write(deleteShoppingExtra(extra.id));
      setExtras((xs) => xs.filter((x) => x.id !== extra.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  // New extras go on the week the list starts in.
  async function addExtra(e: FormEvent) {
    e.preventDefault();
    const name = extraName.trim();
    if (!name) return;
    try {
      const added = await write(addShoppingExtras(start,[{ name, quantity: extraQty.trim() || null }]));
      setExtras((xs) => [...xs, ...added]);
      setExtraName("");
      setExtraQty("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  if (!shopping) return <ErrorBanner>{error}</ErrorBanner>;

  const extras = shopping.extras ?? [];
  const extrasTicked = extras.filter((x) => x.checked).length;
  const extrasDone = extras.length > 0 && extrasTicked === extras.length;
  const extrasCollapsed = folded[EXTRAS] ?? extrasDone;
  const itemCount = shopping.categories.reduce((n, c) => n + c.items.length, 0) + extras.length;

  return (
    <div className="col gap-2 mt-1">
      <ErrorBanner>{error}</ErrorBanner>
      <div className="row between items-baseline">
        <h4 className="m-0">{t("mealplan.shopping.yourList")}</h4>
        <Pill>{t("mealplan.shopping.itemCount", { count: itemCount })}</Pill>
      </div>
      {itemCount === 0 && <Empty>{t("mealplan.shopping.noItems")}</Empty>}
      {shopping.categories.map((cat) => {
        const ticked = cat.items.filter((it) => checked.has(it.key)).length;
        const done = ticked === cat.items.length;
        const collapsed = folded[cat.category] ?? done;
        return (
        <div key={cat.category} className="mb-2">
          <SectionHeader
            label={el.category(cat.category)}
            count={ticked ? `${ticked}/${cat.items.length}` : cat.items.length}
            collapsed={collapsed}
            done={done}
            onToggle={() => toggleFold(cat.category, collapsed)}
          />
          {!collapsed && cat.items.map((item) => {
            const isChecked = checked.has(item.key);
            return (
              <label key={item.key} className={`shop-row ${isChecked ? "checked" : ""}`}>
                <input type="checkbox" checked={isChecked} onChange={() => toggleChecked(item.key, cat.category)} />
                <span className="flex-1">
                  {el.ingredient(item.fdc_id, item.name)}
                  {item.food_id != null && item.note && <span className="tiny muted ml-2">{item.note}</span>}
                </span>
                <span className={`shop-qty ${isChecked ? "checked" : ""}`}>{item.display_quantity} {el.unit(item.display_unit)}</span>
                {item.display_unit !== "g" && item.quantity_g > 0 && (
                  <span className="tiny muted">{t("mealplan.shopping.approxGrams", { grams: Math.round(item.quantity_g) })}</span>
                )}
              </label>
            );
          })}
        </div>
        );
      })}

      <div className="mb-2">
        <SectionHeader
          label={t("mealplan.shopping.extrasHeading")}
          count={extrasTicked ? `${extrasTicked}/${extras.length}` : extras.length}
          collapsed={extrasCollapsed}
          done={extrasDone}
          onToggle={() => toggleFold(EXTRAS, extrasCollapsed)}
        />
        {!extrasCollapsed && extras.map((extra) => (
          <label key={extra.id} className={`shop-row ${extra.checked ? "checked" : ""}`}>
            <input type="checkbox" checked={extra.checked} onChange={() => toggleExtraChecked(extra)} />
            <span className="flex-1">{extra.name}</span>
            {extra.quantity && (
              <span className={`shop-qty ${extra.checked ? "checked" : ""}`}>{extra.quantity}</span>
            )}
            <IconButton
              aria-label={t("mealplan.shopping.extraRemove")}
              onClick={(e) => { e.preventDefault(); void removeExtra(extra); }}
            >
              <X size={14} />
            </IconButton>
          </label>
        ))}
        <form className="row gap-2 mt-2 items-center" onSubmit={addExtra}>
          <Input
            className="flex-1"
            value={extraName}
            onChange={(e) => setExtraName(e.target.value)}
            placeholder={t("mealplan.shopping.extraName")}
            maxLength={120}
          />
          <Input
            className="w-100"
            value={extraQty}
            onChange={(e) => setExtraQty(e.target.value)}
            placeholder={t("mealplan.shopping.extraQty")}
            maxLength={40}
          />
          <Button type="submit" size="sm" disabled={!extraName.trim()}>
            <Plus size={14} /> {t("mealplan.shopping.extraAdd")}
          </Button>
        </form>
      </div>
    </div>
  );
}
