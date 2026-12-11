import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ListOrdered } from "lucide-react";
import { fetchShoppingSections, fetchStoreLayout, updateStoreLayout } from "../api";
import { useEnumLabels } from "../i18n/enums";
import i18n from "../i18n";
import { Button, ErrorBanner, IconButton, List, ListRow, ListRowText, Modal } from "./ui";
import DateRangePicker from "./DateRangePicker";
import ShoppingListBody, { loadLastShoppingRange, type ShoppingRange } from "./ShoppingListBody";

function isoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}
function addDays(iso: string, n: number): string {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + n);
  return isoDate(d);
}
function formatDay(iso: string): string {
  return new Date(iso + "T00:00:00").toLocaleDateString(i18n.language, {
    weekday: "short", month: "short", day: "numeric",
  });
}

function initialRange(): ShoppingRange {
  const last = loadLastShoppingRange();
  if (last) return last;
  const today = isoDate(new Date());
  return { start: today, end: addDays(today, 6) };
}

/** The Handla tab: the list for a range, built on open, with week arrows. */
export default function ShoppingTab() {
  const { t } = useTranslation();
  const [range, setRange] = useState<ShoppingRange>(initialRange);
  const [nonce, setNonce] = useState(0);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [draft, setDraft] = useState<ShoppingRange>(range);
  const [orderOpen, setOrderOpen] = useState(false);

  function step(days: number) {
    setRange((r) => ({ start: addDays(r.start, days), end: addDays(r.end, days) }));
  }

  return (
    <div className="col gap-3">
      <div className="page-head">
        <h1 className="m-0">{t("shoppingTab.title")}</h1>
      </div>

      <div className="row gap-2 items-center between">
        <IconButton aria-label={t("shoppingTab.prevWeek")} onClick={() => step(-7)}>
          <ChevronLeft size={18} />
        </IconButton>
        <Button
          variant="ghost"
          size="sm"
          aria-label={t("shoppingTab.pickDates")}
          onClick={() => { setDraft(range); setPickerOpen(true); }}
        >
          {formatDay(range.start)} → {formatDay(range.end)}
        </Button>
        <IconButton aria-label={t("shoppingTab.nextWeek")} onClick={() => step(7)}>
          <ChevronRight size={18} />
        </IconButton>
      </div>

      <div className="row">
        <Button size="sm" className="ml-auto" onClick={() => setOrderOpen(true)}>
          <ListOrdered size={14} /> {t("shoppingTab.reorder")}
        </Button>
      </div>

      <ShoppingListBody start={range.start} end={range.end} nonce={nonce} />

      <Modal open={pickerOpen} onClose={() => setPickerOpen(false)} title={t("shoppingTab.pickDates")}>
        <div className="col gap-3">
          <DateRangePicker
            start={draft.start}
            end={draft.end}
            onChange={(start, end) => setDraft({ start, end })}
            maxDays={31}
          />
          <div className="row gap-2 ml-auto">
            <Button variant="ghost" size="sm" onClick={() => setPickerOpen(false)}>{t("common.cancel")}</Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => { setRange(draft); setPickerOpen(false); }}
            >
              {t("shoppingTab.showList")}
            </Button>
          </div>
        </div>
      </Modal>

      {orderOpen && (
        <SectionOrderEditor
          onClose={() => setOrderOpen(false)}
          onSaved={() => { setOrderOpen(false); setNonce((n) => n + 1); }}
        />
      )}
    </div>
  );
}

// The household's saved order (unknown leftovers dropped); a section it doesn't
// mention goes just after its default-order neighbour, as the list orders it.
function mergeOrder(defaults: string[], saved: string[]): string[] {
  const order = saved.filter((s, i) => defaults.includes(s) && saved.indexOf(s) === i);
  if (order.length === 0) return [...defaults];
  defaults.forEach((section, i) => {
    if (order.includes(section)) return;
    const prev = defaults.slice(0, i).reverse().find((p) => order.includes(p));
    order.splice(prev ? order.indexOf(prev) + 1 : 0, 0, section);
  });
  return order;
}

function SectionOrderEditor({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { t } = useTranslation();
  const el = useEnumLabels();
  const [defaults, setDefaults] = useState<string[] | null>(null);
  const [order, setOrder] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchShoppingSections(), fetchStoreLayout()])
      .then(([ids, saved]) => {
        if (cancelled) return;
        setDefaults(ids);
        setOrder(mergeOrder(ids, saved));
      })
      .catch((e) => { if (!cancelled) setError(e instanceof Error ? e.message : String(e)); });
    return () => { cancelled = true; };
  }, []);

  function move(index: number, by: number) {
    setOrder((o) => {
      const next = [...o];
      [next[index], next[index + by]] = [next[index + by], next[index]];
      return next;
    });
  }

  async function save(sections: string[]) {
    setBusy(true);
    setError("");
    try {
      await updateStoreLayout(sections);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={t("shoppingTab.reorderTitle")}>
      <div className="col gap-3">
        <p className="small muted m-0">{t("shoppingTab.reorderIntro")}</p>
        <ErrorBanner>{error}</ErrorBanner>
        <List>
          {order.map((section, i) => (
            <ListRow key={section}>
              <ListRowText title={el.category(section)} />
              <IconButton aria-label={t("shoppingTab.moveUp")} disabled={i === 0 || busy} onClick={() => move(i, -1)}>
                <ArrowUp size={16} />
              </IconButton>
              <IconButton
                aria-label={t("shoppingTab.moveDown")}
                disabled={i === order.length - 1 || busy}
                onClick={() => move(i, 1)}
              >
                <ArrowDown size={16} />
              </IconButton>
            </ListRow>
          ))}
        </List>
        <div className="row gap-2">
          <Button variant="ghost" size="sm" disabled={!defaults || busy} onClick={() => defaults && save(defaults)}>
            {t("shoppingTab.reset")}
          </Button>
          <Button variant="ghost" size="sm" className="ml-auto" onClick={onClose}>{t("common.cancel")}</Button>
          <Button variant="primary" size="sm" disabled={!defaults || busy} onClick={() => save(order)}>
            {busy ? t("common.saving") : t("common.save")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
