// Personal admin back-office. English-only by design (only the admin sees it).
// Gated server-side by require_admin AND in App.tsx by me.is_admin — both.
import { useEffect, useMemo, useState } from "react";
import { ChevronRight, GitMerge, Undo2 } from "lucide-react";
import { Button, Card, Chip, Empty, ErrorBanner, Input, Pill, Select, Textarea } from "./ui";
import {
  fetchAdminAliases,
  fetchAdminIngredients,
  fetchAdminRecipes,
  mergeAdminIngredient,
  reloadCatalog,
  saveAdminIngredient,
  saveAdminRecipeTranslations,
  unmergeAdminIngredient,
  type AdminAlias,
  type AdminIngredient,
  type AdminLocaleContent,
  type AdminRecipeTranslation,
} from "../lib/auth-api";

function clean(c: AdminLocaleContent): AdminLocaleContent {
  return { name: c.name.trim(), instructions: c.instructions.map((s) => s.trim()).filter(Boolean) };
}

export default function Admin() {
  const [recipes, setRecipes] = useState<AdminRecipeTranslation[] | null>(null);
  const [error, setError] = useState("");
  const [catalogMsg, setCatalogMsg] = useState("");

  useEffect(() => {
    fetchAdminRecipes()
      .then(setRecipes)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  async function handleReload() {
    setCatalogMsg("");
    try {
      const r = await reloadCatalog();
      setCatalogMsg(`Reloaded — ${r.pantry} pantry items`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <div className="col gap-5">
      <div className="hero">
        <h1>Admin</h1>
        <p>Back-office for translations and catalog data — only you can see this.</p>
      </div>

      <ErrorBanner>{error}</ErrorBanner>

      <Card>
        <div className="row gap-2 items-center">
          <h3 className="flex-1">Recipe translations</h3>
          <Button size="sm" onClick={handleReload}>Reload catalog</Button>
        </div>
        {catalogMsg && <p className="small muted">{catalogMsg}</p>}
        <p className="small muted">
          Edit the English and Swedish name + steps for each recipe in your household.
          One step per line.
        </p>

        {recipes === null && <p className="muted mt-3">Loading…</p>}
        {recipes && recipes.length === 0 && <Empty>No recipes in your household yet.</Empty>}

        <div className="col gap-4 mt-3">
          {recipes?.map((r) => (
            <RecipeRow key={r.id} recipe={r} onError={setError} />
          ))}
        </div>
      </Card>

      <IngredientsPanel onError={setError} />
    </div>
  );
}

// Crude singularizer so "Avocado"/"Avocados", "Berry"/"Berries", "Tomato"/
// "Tomatoes" collapse to one key — good enough for *suggesting* duplicates.
function singular(w: string): string {
  if (w.length <= 3) return w;
  if (w.endsWith("ies")) return w.slice(0, -3) + "y";
  if (/(ses|xes|zes|ches|shes|oes)$/.test(w)) return w.slice(0, -2);
  if (w.endsWith("s") && !w.endsWith("ss")) return w.slice(0, -1);
  return w;
}

function normKey(name: string): string {
  const parts = name.toLowerCase().trim().replace(/\s+/g, " ").split(" ");
  parts[parts.length - 1] = singular(parts[parts.length - 1]);
  return parts.join(" ");
}

function IngredientsPanel({ onError }: { onError: (s: string) => void }) {
  const [all, setAll] = useState<AdminIngredient[] | null>(null);
  const [aliases, setAliases] = useState<AdminAlias[]>([]);
  const [q, setQ] = useState("");
  const [category, setCategory] = useState(""); // "" = all
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  async function refresh() {
    try {
      const [items, al] = await Promise.all([fetchAdminIngredients(), fetchAdminAliases()]);
      setAll(items);
      setAliases(al);
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  const items = all ?? [];
  const categories = useMemo(
    () => Array.from(new Set(items.map((i) => i.category))).sort(),
    [items],
  );

  // Computed over the whole pantry, not the filtered view — duplicates can
  // straddle categories ("Avocado" in Produce vs "Avocados" in Vegetables).
  const dupes = useMemo(() => {
    const by = new Map<string, AdminIngredient[]>();
    for (const it of items) {
      const k = normKey(it.simple_name);
      const arr = by.get(k);
      if (arr) arr.push(it);
      else by.set(k, [it]);
    }
    return Array.from(by.values()).filter((g) => g.length > 1);
  }, [items]);

  const ql = q.trim().toLowerCase();
  const grouped = useMemo(() => {
    const by = new Map<string, AdminIngredient[]>();
    for (const it of items) {
      if (category && it.category !== category) continue;
      if (ql && !it.simple_name.toLowerCase().includes(ql) && !(it.name_sv ?? "").toLowerCase().includes(ql))
        continue;
      const arr = by.get(it.category);
      if (arr) arr.push(it);
      else by.set(it.category, [it]);
    }
    return Array.from(by.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [items, category, ql]);

  function toggle(cat: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat);
      else next.add(cat);
      return next;
    });
  }

  const searching = ql.length > 0; // a search expands every group so matches are visible

  return (
    <Card>
      <h3>Ingredient names (EN / SV)</h3>
      <p className="small muted">
        Edit the English + Swedish display names, fold duplicates together, and browse by
        category. Saving updates Supabase and reloads the catalog.
      </p>

      {all === null && <p className="muted mt-3">Loading…</p>}

      {all && (
        <>
          {dupes.length > 0 && (
            <DuplicatesSection groups={dupes} onChanged={refresh} onError={onError} />
          )}
          {aliases.length > 0 && (
            <AliasesSection aliases={aliases} onChanged={refresh} onError={onError} />
          )}

          <div className="row gap-2 wrap mt-3">
            <Input
              className="flex-1 min-w-240"
              placeholder="Search ingredients…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <Select
              value={category}
              onChange={setCategory}
              aria-label="Filter by category"
              options={[
                { value: "", label: "All categories" },
                ...categories.map((c) => ({ value: c, label: c })),
              ]}
            />
          </div>

          {grouped.length === 0 && <Empty>No matches.</Empty>}

          <div className="col-2 mt-3">
            {grouped.map(([cat, rows]) => {
              const open = searching || expanded.has(cat);
              return (
                <div key={cat} className="col-2">
                  <button className="section-head" onClick={() => toggle(cat)}>
                    <ChevronRight size={16} className={"chev" + (open ? " open" : "")} />
                    <span className="fw-600 flex-1">{cat}</span>
                    <Pill>{rows.length}</Pill>
                  </button>
                  {open && (
                    <div className="col-2 pl-24">
                      {rows.map((it) => (
                        <IngredientRow key={it.fdc_id} item={it} onError={onError} />
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </>
      )}
    </Card>
  );
}

function DuplicatesSection({
  groups,
  onChanged,
  onError,
}: {
  groups: AdminIngredient[][];
  onChanged: () => Promise<void>;
  onError: (s: string) => void;
}) {
  const [open, setOpen] = useState(true);
  return (
    <div className="col-2 mt-3">
      <button className="section-head" onClick={() => setOpen((o) => !o)}>
        <ChevronRight size={16} className={"chev" + (open ? " open" : "")} />
        <span className="fw-600 flex-1">Possible duplicates</span>
        <Pill variant="warm">{groups.length}</Pill>
      </button>
      {open && (
        <div className="col-2 pl-24">
          {groups.map((g) => (
            <DuplicateGroup
              key={g.map((m) => m.fdc_id).join("-")}
              members={g}
              onChanged={onChanged}
              onError={onError}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function DuplicateGroup({
  members,
  onChanged,
  onError,
}: {
  members: AdminIngredient[];
  onChanged: () => Promise<void>;
  onError: (s: string) => void;
}) {
  const [canonical, setCanonical] = useState(members[0].fdc_id);
  const [busy, setBusy] = useState(false);
  const keepName = members.find((m) => m.fdc_id === canonical)?.simple_name ?? "";

  async function merge() {
    setBusy(true);
    try {
      for (const m of members) {
        if (m.fdc_id !== canonical) await mergeAdminIngredient(m.fdc_id, canonical);
      }
      await onChanged();
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="inset col-2">
      <span className="tiny muted">Pick the one to keep — the rest become aliases of it</span>
      <div className="row gap-2 wrap">
        {members.map((m) => (
          <Chip key={m.fdc_id} active={m.fdc_id === canonical} onClick={() => setCanonical(m.fdc_id)}>
            {m.simple_name} <span className="tiny muted">· {m.category}</span>
          </Chip>
        ))}
      </div>
      <Button size="sm" variant="primary" onClick={merge} disabled={busy}>
        <GitMerge size={14} /> Merge {members.length - 1} into “{keepName}”
      </Button>
    </div>
  );
}

function AliasesSection({
  aliases,
  onChanged,
  onError,
}: {
  aliases: AdminAlias[];
  onChanged: () => Promise<void>;
  onError: (s: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);

  async function unmerge(aliasFdc: number) {
    setBusy(aliasFdc);
    try {
      await unmergeAdminIngredient(aliasFdc);
      await onChanged();
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="col-2 mt-3">
      <button className="section-head" onClick={() => setOpen((o) => !o)}>
        <ChevronRight size={16} className={"chev" + (open ? " open" : "")} />
        <span className="fw-600 flex-1">Merged (hidden) ingredients</span>
        <Pill>{aliases.length}</Pill>
      </button>
      {open && (
        <div className="col-2 pl-24">
          {aliases.map((a) => (
            <div key={a.alias_fdc_id} className="row gap-2 wrap items-center inset">
              <span className="flex-1">
                {a.alias_name ?? `#${a.alias_fdc_id}`}{" "}
                <span className="tiny muted">→ {a.canonical_name ?? `#${a.canonical_fdc_id}`}</span>
              </span>
              <Button
                size="sm"
                variant="ghost"
                disabled={busy === a.alias_fdc_id}
                onClick={() => unmerge(a.alias_fdc_id)}
              >
                <Undo2 size={14} /> Unmerge
              </Button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function IngredientRow({ item, onError }: { item: AdminIngredient; onError: (s: string) => void }) {
  const [en, setEn] = useState(item.simple_name);
  const [sv, setSv] = useState(item.name_sv ?? "");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  async function save() {
    setSaving(true);
    setSaved(false);
    try {
      await saveAdminIngredient(item.fdc_id, { simple_name: en, name_sv: sv.trim() || null });
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2000);
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="row gap-2 wrap items-center inset">
      <Input className="flex-1 min-w-100" value={en} onChange={(e) => setEn(e.target.value)} />
      <Input
        className="flex-1 min-w-100"
        placeholder="(Swedish)"
        value={sv}
        onChange={(e) => setSv(e.target.value)}
      />
      <span className="tiny muted">{item.category}</span>
      <Button size="sm" variant="primary" onClick={save} disabled={saving}>
        {saving ? "…" : "Save"}
      </Button>
      {saved && <span className="tiny muted">Saved</span>}
    </div>
  );
}

function RecipeRow({
  recipe,
  onError,
}: {
  recipe: AdminRecipeTranslation;
  onError: (s: string) => void;
}) {
  const [en, setEn] = useState<AdminLocaleContent>(recipe.en);
  const [sv, setSv] = useState<AdminLocaleContent>(recipe.sv);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  async function save() {
    setSaving(true);
    setSaved(false);
    try {
      await saveAdminRecipeTranslations(recipe.id, clean(en), clean(sv));
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2000);
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card variant="soft">
      <p className="small muted">{recipe.base_name}</p>
      <div className="row gap-4 wrap items-start mt-2">
        <LocaleEditor title="English" value={en} onChange={setEn} />
        <LocaleEditor title="Svenska" value={sv} onChange={setSv} />
      </div>
      <div className="row gap-2 mt-3 items-center">
        <Button size="sm" variant="primary" onClick={save} disabled={saving}>
          {saving ? "Saving…" : "Save"}
        </Button>
        {saved && <span className="small muted">Saved</span>}
      </div>
    </Card>
  );
}

function LocaleEditor({
  title,
  value,
  onChange,
}: {
  title: string;
  value: AdminLocaleContent;
  onChange: (v: AdminLocaleContent) => void;
}) {
  return (
    <div className="flex-1 min-w-300">
      <p className="small">{title}</p>
      <Input value={value.name} onChange={(e) => onChange({ ...value, name: e.target.value })} />
      <Textarea
        className="mt-2"
        rows={6}
        value={value.instructions.join("\n")}
        onChange={(e) => onChange({ ...value, instructions: e.target.value.split("\n") })}
      />
    </div>
  );
}
