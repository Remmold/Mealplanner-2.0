import { supabase } from "./lib/supabase";
import i18n from "./i18n";

const BASE = "/api";

// Active UI language as a backend locale ('en' | 'sv'), for endpoints that
// return locale-aware recipe text (recipes, calendar meals, plans).
function activeLocale(): string {
  return i18n.language?.startsWith("sv") ? "sv" : "en";
}

// ------------------------------------------------------------------
// Auth-injecting fetch wrapper. Every request to the backend carries the
// authenticated user's Supabase JWT so the backend can resolve the
// current household via Depends(get_current_household_id).
// Pre-pends BASE so call sites just pass the path ("/recipes", etc.).
// ------------------------------------------------------------------
async function authFetch(path: string, init?: RequestInit): Promise<Response> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init?.headers as Record<string, string> | undefined) ?? {}),
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  return fetch(`${BASE}${path}`, { ...init, headers });
}

// ------------------------------------------------------------------
// Cross-component refresh signal
// ------------------------------------------------------------------
// The chat agent can mutate recipes / meal plans / pantry behind the user's
// back. Components subscribe to this so they refetch after agent turns or
// other writes. Dispatch with `dataChanged()` after any mutation that other
// views might care about.
type DataKind = "recipes" | "meal_plans" | "meals" | "pantry" | "*";

const listeners = new Set<(kind: DataKind) => void>();

export function dataChanged(kind: DataKind = "*") {
  for (const l of listeners) {
    try { l(kind); } catch {}
  }
}

export function onDataChanged(handler: (kind: DataKind) => void): () => void {
  listeners.add(handler);
  return () => listeners.delete(handler);
}

// ------------------------------------------------------------------
// Navigation intents — used by chat cards / inline chat links to jump
// to a related view. `openGenerator` on the plan intent additionally
// triggers the weekly-plan wizard on arrival.
// ------------------------------------------------------------------
export type NavIntent =
  | { tab: "recipe"; recipe_id?: string }
  | { tab: "plan"; plan_id?: string; openGenerator?: boolean; week_start?: string }
  | { tab: "shopping" }
  | { tab: "profile" }
  | { tab: "explore"; slot?: SlotFilter };

const navListeners = new Set<(intent: NavIntent) => void>();
export function navigateTo(intent: NavIntent) {
  for (const l of navListeners) { try { l(intent); } catch {} }
}
export function onNavigate(handler: (intent: NavIntent) => void): () => void {
  navListeners.add(handler);
  return () => navListeners.delete(handler);
}

// --- USDA Generic Ingredients ---

export interface Ingredient {
  fdc_id: number;
  name: string;
  food_group: string;
  subcategory: string | null;
  energy_kcal_100g: number | null;
  proteins_100g: number | null;
  carbohydrates_100g: number | null;
  sugars_100g: number | null;
  fat_100g: number | null;
  saturated_fat_100g: number | null;
  fiber_100g: number | null;
  salt_100g: number | null;
}

export interface RecipeNutrition {
  total_energy_kcal: number;
  total_proteins_g: number;
  total_carbohydrates_g: number;
  total_sugars_g: number;
  total_fat_g: number;
  total_saturated_fat_g: number;
  total_fiber_g: number;
  total_salt_g: number;
  total_weight_g: number;
  items_found: number;
  items_missing: number[];
}

export async function fetchIngredientCategories(): Promise<string[]> {
  const res = await authFetch(`/ingredients/categories`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function fetchIngredients(params?: Record<string, string>): Promise<Ingredient[]> {
  const qs = params ? new URLSearchParams(params).toString() : "";
  const res = await authFetch(`/ingredients${qs ? `?${qs}` : ""}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function aggregateRecipe(
  items: { fdc_id: number; quantity_g: number }[]
): Promise<RecipeNutrition> {
  const res = await authFetch(`/ingredients/aggregate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(items),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// Per-ingredient icon images are generated lazily on first use and cached by
// fdc_id; this asks the backend to generate any that are missing (best-effort,
// fire-and-forget). Served at /api/ingredient-images/<fdc_id>.png.
export async function ensureIngredientImages(fdcIds: number[]): Promise<void> {
  const ids = Array.from(new Set(fdcIds)).filter((n) => Number.isFinite(n));
  if (ids.length === 0) return;
  try {
    await authFetch(`/ingredient-images/ensure`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fdc_ids: ids }),
    });
  } catch {
    /* best-effort — images simply fall back to the category icon */
  }
}

// --- Recipe CRUD ---

// A legacy line (fdc_id + quantity_g) or a product line (food_id, amount, unit,
// label; quantity_g is its grams, null when the unit can't be resolved).
// ingredient_name is the product's or the USDA food's name.
export interface RecipeIngredient {
  fdc_id: number | null;
  quantity_g: number | null;
  ingredient_name: string | null;
  food_id: number | null;
  amount: number | null;
  unit: string | null;
  label: string | null;
}

export interface Recipe {
  id: string;
  household_id: string;
  name: string;
  ingredients: RecipeIngredient[];
  instructions: string[];
  servings: number;
  meal_type: "breakfast" | "lunch" | "dinner" | null;
  image_path: string | null;
  created_at: string;
  updated_at: string;
  /** From its products; null unless every line is a product line. */
  kcal_per_portion?: number | null;
}

export async function regenerateRecipeImage(recipeId: string): Promise<void> {
  const res = await authFetch(`/recipes/${recipeId}/image/regenerate`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export async function fetchRecipes(): Promise<Recipe[]> {
  const res = await authFetch(`/recipes?locale=${activeLocale()}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function fetchRecipe(id: string): Promise<Recipe> {
  const res = await authFetch(`/recipes/${id}?locale=${activeLocale()}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function createRecipe(
  name: string,
  ingredients: { fdc_id: number; quantity_g: number }[],
  instructions: string[] = [],
  servings: number = 4,
  meal_type: "breakfast" | "lunch" | "dinner" | null = null,
): Promise<Recipe> {
  const res = await authFetch(`/recipes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, ingredients, instructions, servings, meal_type }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function updateRecipe(
  id: string,
  data: {
    name?: string;
    ingredients?: { fdc_id: number; quantity_g: number }[];
    instructions?: string[];
    servings?: number;
    meal_type?: "breakfast" | "lunch" | "dinner" | null;
  }
): Promise<Recipe> {
  const res = await authFetch(`/recipes/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function deleteRecipe(id: string): Promise<void> {
  const res = await authFetch(`/recipes/${id}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

// --- Recipe Generation ---

export interface GeneratedIngredient {
  fdc_id: number;
  name: string;
  quantity_g: number;
}

export interface GeneratedRecipe {
  name: string;
  ingredients: GeneratedIngredient[];
  instructions: string[];
}

export async function generateRecipe(prompt: string): Promise<GeneratedRecipe> {
  const res = await authFetch(`/recipes/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

/** Decode any browser-displayable image (incl. iPhone HEIC) and re-encode as a
 *  downscaled JPEG. Fixes HEIC uploads the backend (PIL) can't read, and shrinks
 *  the payload before it leaves the phone. */
async function toJpeg(file: File, maxPx = 1600): Promise<Blob> {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const scale = Math.min(1, maxPx / Math.max(img.naturalWidth, img.naturalHeight, 1));
    const w = Math.max(1, Math.round(img.naturalWidth * scale));
    const h = Math.max(1, Math.round(img.naturalHeight * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    canvas.getContext("2d")!.drawImage(img, 0, 0, w, h);
    return await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("image encode failed"))), "image/jpeg", 0.9),
    );
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** Extract a structured recipe from photo(s). Multipart upload — can't use
 *  authFetch (which forces application/json); the browser sets the boundary.
 *  Photos are converted to JPEG client-side so HEIC (iPhone) works too. */
export async function generateRecipeFromImages(files: File[]): Promise<GeneratedRecipe> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  const fd = new FormData();
  for (const f of files) fd.append("files", await toJpeg(f), "page.jpg");
  const res = await fetch(`${BASE}/recipes/from-images?locale=${activeLocale()}`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: fd,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const b = await res.json(); if (b?.detail) msg = b.detail; } catch { /* keep status */ }
    throw new Error(msg);
  }
  return res.json();
}

/** Set a recipe's image from a photo. The backend crops it to a square and
 *  enhances it to match the app's recipe-image format. */
export async function uploadRecipeImage(recipeId: string, file: File): Promise<void> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  const fd = new FormData();
  fd.append("file", await toJpeg(file), "dish.jpg");
  const res = await fetch(`${BASE}/recipes/${encodeURIComponent(recipeId)}/image`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: fd,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const b = await res.json(); if (b?.detail) msg = b.detail; } catch { /* keep status */ }
    throw new Error(msg);
  }
}

/** Seed N profile-matched starter recipes into the current household.
 *  Idempotent: skips recipes the household already has by name.
 *  Returns the names that were actually created. */
export async function seedStarterRecipes(count: number = 12): Promise<string[]> {
  const qs = new URLSearchParams({ count: String(count) }).toString();
  const res = await authFetch(`/recipes/seed-starters?${qs}`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  const body = await res.json();
  return body.created as string[];
}

// --- Explore (Tinder-style recipe discovery) ---

export type SlotFilter = "any" | "breakfast" | "lunch" | "dinner";

export interface ExploreCard {
  id: string;
  name: string;
  meal_type: "breakfast" | "lunch" | "dinner" | null;
  cuisine: string[];
  dietary: string[];
  time_min: number | null;
  source: "starter_corpus" | "llm" | "household_share";
  image_path: string | null;
  ingredients_preview: string[];
  ingredient_count: number;
  step_count: number;
  match_reasons: string[];
}

export interface SwipeResult {
  saved_recipe_id: string | null;
  saved_recipe_name: string | null;
  profile_added_cuisines: string[];
}

export interface ExploreStats {
  likes: number;
  skips: number;
  pool_size: number;
}

export interface ExploreRecipeDetail {
  id: string;
  name: string;
  meal_type: "breakfast" | "lunch" | "dinner" | null;
  cuisine: string[];
  dietary: string[];
  time_min: number | null;
  source: "starter_corpus" | "llm" | "household_share";
  image_path: string | null;
  ingredients: Array<{
    fdc_id: number;
    name: string | null;
    quantity_g: number;
    display_quantity: number | null;
    display_unit: string | null;
  }>;
  instructions: string[];
}

export async function fetchExploreRecipeDetail(id: string): Promise<ExploreRecipeDetail> {
  const res = await authFetch(`/explore/recipe/${id}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function fetchExploreDeck(slot: SlotFilter = "any", count = 20): Promise<ExploreCard[]> {
  const qs = new URLSearchParams({ slot, count: String(count) }).toString();
  const res = await authFetch(`/explore/deck?${qs}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function swipeRecipe(
  public_recipe_id: string,
  direction: "like" | "skip",
): Promise<SwipeResult> {
  const res = await authFetch(`/explore/swipe`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ public_recipe_id, direction }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function undoLastSwipe(): Promise<SwipeResult> {
  const res = await authFetch(`/explore/undo`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function fetchExploreStats(): Promise<ExploreStats> {
  const res = await authFetch(`/explore/stats`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// --- Shopping list ---

export interface ShoppingListItem {
  key: string; // "fdc:<id>" for legacy and always-buy lines, "food:<id>" for product lines
  food_id: number | null;
  fdc_id: number | null;
  name: string;
  category: string;
  quantity_g: number;
  display_quantity: number;
  display_unit: string;
  source: "recipe" | "template" | "both";
  note: string | null;
}

export interface ShoppingListCategory {
  category: string;
  sort_index: number;
  items: ShoppingListItem[];
}

// A free-text item for one Mon–Sun week ("Milk" / "2 l"), outside the dinners.
export interface ShoppingExtra {
  id: string;
  week_start: string;
  name: string;
  quantity: string | null;
  checked: boolean;
}

export interface ShoppingList {
  categories: ShoppingListCategory[];
  missing_recipes: string[];
  extras: ShoppingExtra[];
}

export async function generateShoppingList(
  selections: { recipe_id: string; portions: number }[],
  includeTemplate: boolean = true,
): Promise<ShoppingList> {
  const qs = new URLSearchParams({ include_template: String(includeTemplate) }).toString();
  const res = await authFetch(`/shopping-lists/generate?${qs}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(selections),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// --- Shopping list template (household baseline items) ---

export interface ShoppingTemplateItem {
  fdc_id: number;
  name: string;
  category: string;
  quantity_g: number;
  display_quantity: number;
  display_unit: string;
  note: string | null;
}

export async function fetchShoppingTemplate(): Promise<ShoppingTemplateItem[]> {
  const res = await authFetch(`/shopping-lists/template`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function upsertShoppingTemplateItem(
  fdc_id: number,
  quantity_g: number,
  note: string | null = null,
): Promise<ShoppingTemplateItem> {
  const res = await authFetch(`/shopping-lists/template`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fdc_id, quantity_g, note }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function deleteShoppingTemplateItem(fdc_id: number): Promise<void> {
  const res = await authFetch(`/shopping-lists/template/${fdc_id}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export interface IngredientUnit {
  display_unit: string;
  grams_per_unit: number;
  round_step: number;
}

export async function fetchIngredientUnits(): Promise<Record<number, IngredientUnit>> {
  const res = await authFetch(`/shopping-lists/ingredient-units`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// Every store section id, in the default walking order.
export async function fetchShoppingSections(): Promise<string[]> {
  const res = await authFetch(`/shopping-lists/sections`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function fetchStoreLayout(): Promise<string[]> {
  const res = await authFetch(`/shopping-lists/store-layout`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// --- USDA search & pantry ---

export interface UsdaSearchResult {
  fdc_id: number;
  name: string;
  food_group: string | null;
  mapped_category: string;
  energy_kcal_100g: number | null;
  proteins_100g: number | null;
  in_pantry: boolean;
}

export interface PantryEntry {
  fdc_id: number;
  simple_name: string;
  category: string;
  subcategory: string | null;
}

export async function searchUsda(query: string, limit = 50): Promise<UsdaSearchResult[]> {
  const qs = new URLSearchParams({ q: query, limit: String(limit) }).toString();
  const res = await authFetch(`/ingredients/usda-search?${qs}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function addToPantry(
  fdc_id: number,
  simple_name?: string,
  category?: string
): Promise<PantryEntry> {
  const res = await authFetch(`/pantry`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fdc_id, simple_name, category }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function updateStoreLayout(categories: string[]): Promise<string[]> {
  const res = await authFetch(`/shopping-lists/store-layout`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(categories),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// --- Meal plans ---

export interface MealPlanEntry {
  id: string;
  recipe_id: string;
  recipe_name: string | null;
  plan_date: string;
  slot: string | null;
  portions: number;
  source_entry_id: string | null;   // set on a lunch bag: the cook it came from
  lunch_bags: number;                // on a cook: how many lunch bags it yields
}

// --- Flat calendar (the canonical model) -----------------------------------

export interface MealEntry {
  id: string;
  recipe_id: string;
  recipe_name: string | null;
  plan_date: string;             // ISO YYYY-MM-DD
  slot: "breakfast" | "lunch" | "dinner" | null;
  portions: number;
  image_path: string | null;
  source_entry_id: string | null;   // set on a lunch bag: the cook it came from
  lunch_bags: number;                // on a cook: how many lunch bags it yields
}

export async function fetchMeals(start: string, end: string): Promise<MealEntry[]> {
  const qs = new URLSearchParams({ start, end, locale: activeLocale() }).toString();
  const res = await authFetch(`/meals?${qs}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function createMeal(input: {
  recipe_id: string;
  plan_date: string;
  slot?: string | null;
  portions: number;
}): Promise<MealEntry> {
  const res = await authFetch(`/meals?locale=${activeLocale()}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function updateMeal(
  id: string,
  patch: { plan_date?: string; slot?: string | null; portions?: number },
): Promise<MealEntry> {
  const res = await authFetch(`/meals/${id}?locale=${activeLocale()}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function deleteMeal(id: string): Promise<void> {
  const res = await authFetch(`/meals/${id}`, { method: "DELETE" });
  if (!res.ok && res.status !== 204) throw new Error(`${res.status} ${res.statusText}`);
}

export async function mealsShoppingList(
  start: string,
  end: string,
  includeTemplate: boolean = true,
): Promise<ShoppingList> {
  const qs = new URLSearchParams({
    start, end, include_template: String(includeTemplate),
  }).toString();
  const res = await authFetch(`/meals/shopping-list?${qs}`, { method: "POST" });
  if (!res.ok) {
    // Surface the FastAPI `detail` (e.g. "No meals on the calendar in that
    // range") instead of a bare status line, so the user knows what to fix.
    let msg = `${res.status} ${res.statusText}`;
    try { const body = await res.json(); if (body?.detail) msg = body.detail; } catch { /* keep status */ }
    throw new Error(msg);
  }
  return res.json();
}

export interface DayEaters { plan_date: string; eaters: number }

/** Nights with an explicit headcount; every other night defaults to both of us. */
export async function fetchDayEaters(start: string, end: string): Promise<DayEaters[]> {
  const qs = new URLSearchParams({ start, end }).toString();
  const res = await authFetch(`/meals/eaters?${qs}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

/** Sets a night's headcount and resizes that night's dinners to match. */
export async function setDayEaters(plan_date: string, eaters: number): Promise<DayEaters> {
  const res = await authFetch(`/meals/eaters`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ plan_date, eaters }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function fetchShoppingChecks(rangeKey: string): Promise<string[]> {
  const qs = new URLSearchParams({ range_key: rangeKey }).toString();
  const res = await authFetch(`/shopping-lists/checks?${qs}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function setShoppingCheck(rangeKey: string, lineKey: string, checked: boolean): Promise<void> {
  const res = await authFetch(`/shopping-lists/checks`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ range_key: rangeKey, key: lineKey, checked }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export async function fetchShoppingExtras(start: string, end: string): Promise<ShoppingExtra[]> {
  const qs = new URLSearchParams({ start, end }).toString();
  const res = await authFetch(`/shopping-lists/extras?${qs}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

/** Adds items to the Mon–Sun week containing `weekOf`. */
export async function addShoppingExtras(
  weekOf: string,
  items: { name: string; quantity: string | null }[],
): Promise<ShoppingExtra[]> {
  const qs = new URLSearchParams({ week_of: weekOf }).toString();
  const res = await authFetch(`/shopping-lists/extras?${qs}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(items),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function setShoppingExtraChecked(id: string, checked: boolean): Promise<void> {
  const res = await authFetch(`/shopping-lists/extras/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ checked }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export async function deleteShoppingExtra(id: string): Promise<void> {
  const res = await authFetch(`/shopping-lists/extras/${id}`, { method: "DELETE" });
  if (!res.ok && res.status !== 204) throw new Error(`${res.status} ${res.statusText}`);
}

export interface MealPlan {
  id: string;
  household_id: string;
  name: string;
  start_date: string;
  entries: MealPlanEntry[];
  created_at: string;
  updated_at: string;
}

export interface MealPlanEntryInput {
  recipe_id: string;
  plan_date: string;
  slot?: string | null;
  portions: number;
}

export async function fetchMealPlans(): Promise<MealPlan[]> {
  const res = await authFetch(`/meal-plans`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function createMealPlan(
  name: string,
  start_date: string,
  entries: MealPlanEntryInput[] = []
): Promise<MealPlan> {
  const res = await authFetch(`/meal-plans`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, start_date, entries }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function updateMealPlan(
  id: string,
  data: { name?: string; start_date?: string; entries?: MealPlanEntryInput[] }
): Promise<MealPlan> {
  const res = await authFetch(`/meal-plans/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function deleteMealPlan(id: string): Promise<void> {
  const res = await authFetch(`/meal-plans/${id}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export interface SlotConfig {
  slot: string;                         // "breakfast" | "lunch" | "dinner"
  portions: number;                     // servings-sets per meal (>1 for batch cook)
  distinct_meals?: number | null;       // cap distinct dishes in this slot across the week
}

export interface GenerateMealPlanInput {
  prompt: string;
  start_date: string;
  days?: number;
  servings?: number;
  slot_configs: SlotConfig[];
  // Calendar entry_ids the user chose to overwrite in the pre-flight. Any other
  // already-occupied day is kept and skipped (never double-booked).
  replace_entry_ids?: string[];
  // Day offsets (0 = start_date) flagged as "just one of us eating": sized for
  // one portion and filled leftover-first.
  solo_day_offsets?: number[];
  // Active UI language ('en' | 'sv') so generated recipes come out in it.
  locale?: string;
}

export interface CalendarConflict {
  entry_id: string;
  plan_date: string;            // ISO YYYY-MM-DD
  slot: string;
  recipe_id: string | null;
  recipe_name: string | null;
  portions: number;
}

/** Meals already occupying the given slots in [start, end] (inclusive). The
 * week wizard calls this first to offer keep/replace per occupied day. */
export async function fetchCalendarConflicts(
  start: string,
  end: string,
  slots: string[],
): Promise<CalendarConflict[]> {
  const params = new URLSearchParams({ start, end });
  for (const s of slots) params.append("slots", s);
  const res = await authFetch(`/meal-plans/conflicts?${params.toString()}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

/** One progress event from the streaming /meal-plans/generate endpoint. */
export type GenerateEvent =
  | { type: "planning_start"; brief: string; days: number; slots: string[] }
  | { type: "planning_done"; meals_proposed: number; recipes_to_generate: number; plan_name: string }
  | { type: "recipe_start"; index: number; prompt: string; reason?: string }
  | { type: "recipe_done"; index: number; name: string; duration: number }
  | { type: "recipe_failed"; index: number; prompt: string; error: string }
  | { type: "persisting" }
  | { type: "complete"; plan: MealPlan; total_duration: number }
  | { type: "error"; message: string };

/**
 * Streams the meal-plan generator. Calls `onEvent` for every NDJSON event as
 * it arrives; resolves with the final saved plan from the `complete` event.
 * Throws if the stream ends without `complete`, or emits an `error` event.
 */
export async function generateMealPlan(
  input: GenerateMealPlanInput,
  onEvent: (event: GenerateEvent) => void,
): Promise<MealPlan> {
  const res = await authFetch(`/meal-plans/generate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });

  if (!res.ok) {
    let detail: string = res.statusText;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch { /* keep statusText */ }
    throw new Error(`${res.status} ${detail}`);
  }
  if (!res.body) throw new Error("No response body");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let plan: MealPlan | null = null;
  let lastError: string | null = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    // NDJSON: events separated by \n
    let nl = buffer.indexOf("\n");
    while (nl >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (line) {
        try {
          const event = JSON.parse(line) as GenerateEvent;
          onEvent(event);
          if (event.type === "complete") plan = event.plan;
          if (event.type === "error") lastError = event.message;
        } catch {
          // Skip malformed line — backend should never emit one.
        }
      }
      nl = buffer.indexOf("\n");
    }
  }

  if (lastError) throw new Error(lastError);
  if (!plan) throw new Error("Generator finished without returning a plan");
  return plan;
}

/** Re-roll the flagged days of a saved plan, keeping the rest. Returns the
 * updated plan. The user flags only a few days, so this is a normal (non-stream)
 * request — show a spinner while it runs. */
export async function regenerateMealPlan(
  planId: string,
  flaggedEntryIds: string[],
  prompt: string,
  servings: number,
  locale?: string,
): Promise<MealPlan> {
  const res = await authFetch(`/meal-plans/${planId}/regenerate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ flagged_entry_ids: flaggedEntryIds, prompt, servings, locale }),
  });
  if (!res.ok) {
    let detail: string = res.statusText;
    try {
      const body = await res.json();
      detail = body?.detail ?? detail;
    } catch { /* keep statusText */ }
    throw new Error(`${res.status} ${detail}`);
  }
  return res.json();
}

export async function mealPlanShoppingList(id: string): Promise<ShoppingList> {
  const res = await authFetch(`/meal-plans/${id}/shopping-list`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// --- Chat ---

export interface ChatSessionSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface ChatSessionDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: ChatMessage[];
}

export interface ProposedAction {
  id: string;
  kind: string;
  summary: string;
  params: Record<string, unknown>;
}

export interface SendMessageResponse {
  reply: string;
  pending: ProposedAction[];
  session_id: string;
}

export interface ResolveResponse {
  id: string;
  status: "accepted" | "rejected" | "failed";
  result: string | null;
  created: Record<string, string> | null;
}

export async function acceptPending(id: string): Promise<ResolveResponse> {
  const res = await authFetch(`/chat/pending/${id}/accept?locale=${activeLocale()}`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function rejectPending(id: string): Promise<ResolveResponse> {
  const res = await authFetch(`/chat/pending/${id}/reject`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function listChatSessions(): Promise<ChatSessionSummary[]> {
  const res = await authFetch(`/chat/sessions`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function createChatSession(): Promise<ChatSessionDetail> {
  const res = await authFetch(`/chat/sessions`, { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function getChatSession(id: string): Promise<ChatSessionDetail> {
  const res = await authFetch(`/chat/sessions/${id}`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function deleteChatSession(id: string): Promise<void> {
  const res = await authFetch(`/chat/sessions/${id}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

// --- Household profile ---

export interface HouseholdProfile {
  family_size: number | null;
  dietary: string[];
  allergies: string[];
  dislikes: string[];
  likes: string[];
  typical_cook_time_min: number | null;
  batch_cook_preference: string | null;
  kitchen_equipment: string[];
  cuisines: string[];
  budget_level: string | null;
  notes: string[];
  visible_slots: string[];
  max_ingredients_to_buy: number | null;
  updated_at: string | null;
}

export type ProfilePatch = Partial<{
  family_size: number | null;
  dietary: string[];
  allergies: string[];
  dislikes: string[];
  likes: string[];
  typical_cook_time_min: number | null;
  batch_cook_preference: string | null;
  kitchen_equipment: string[];
  cuisines: string[];
  budget_level: string | null;
  notes: string[];
  visible_slots: string[];
  max_ingredients_to_buy: number | null;
  append_notes: string[];
}>;

export async function fetchProfile(): Promise<HouseholdProfile> {
  const res = await authFetch(`/profile`);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function patchProfile(patch: ProfilePatch): Promise<HouseholdProfile> {
  const res = await authFetch(`/profile`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

export async function resetProfile(): Promise<void> {
  const res = await authFetch(`/profile`, { method: "DELETE" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export async function sendChatMessage(id: string, content: string): Promise<SendMessageResponse> {
  const res = await authFetch(`/chat/sessions/${id}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, locale: activeLocale() }),
  });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}

// ------------------------------------------------------------------
// Calorie tracking
// ------------------------------------------------------------------

export type MealSlot = "breakfast" | "lunch" | "dinner" | "snack";
export type Sex = "male" | "female";
export type Activity = "sedentary" | "light" | "moderate" | "active" | "very_active";

export interface Per100 { kcal: number; protein_g: number; carbs_g: number; fat_g: number }
export interface Serving { unit: string; label_sv: string; label_en: string; grams: number }
// Snapshot of a food as logged; key = "slv:<n>" | "off:<barcode>" | "est:<name>".
export interface Food {
  key: string;
  name: string;
  name_en: string | null;
  official_name: string | null;
  brand: string | null;
  per100: Per100;
  servings: Serving[];
  default_unit: string;
  estimated: boolean;
  user_edited?: boolean;
}
// A food plus the portion to suggest (last used, favourite, or 1 × default unit).
export interface FoodHit { food: Food; amount: number; unit: string; recent: boolean; favorite: boolean }
export interface DraftItem { food: Food; amount: number; unit: string }
export interface FoodDraft { title: string; slot: MealSlot; items: DraftItem[] }
export interface Totals { kcal: number; protein_g: number; carbs_g: number; fat_g: number }
export interface Targets extends Totals { bmr: number; tdee: number; floored: boolean }
export interface FoodEntry {
  id: string;
  eaten_on: string;
  slot: MealSlot;
  title: string;
  source: string;
  food: Food | null;
  amount: number | null;
  unit: string | null;
  grams: number | null;
  totals: Totals;
}
export interface DayLog {
  date: string;
  // After the weekly budget's catch-up; base_target_kcal is the normal target.
  targets: Targets | null;
  meal_targets: Record<MealSlot, number> | null;
  totals: Totals;
  entries: FoodEntry[];
  base_target_kcal: number | null;
}

// ---- Weekly kcal budget -------------------------------------------------
export interface BudgetDay { day: string; target: number | null; eaten: number | null; adjusted: number | null }
export interface WeekBudget {
  week_start: string;
  week_end: string;
  days: BudgetDay[];
  budget: number;
  eaten_so_far: number;
  balance_before: number;
  remaining_days: number;
  base: number | null;
  adjusted: number | null;
  floor_limited: boolean;
  cap_limited: boolean;
  unabsorbed: number;
}
export interface HistoryWeek {
  week_start: string;
  budget: number;
  counted: number;
  balance: number;
  logged_days: number;
  days_so_far: number;
}
export interface KcalHistory { days: BudgetDay[]; weeks: HistoryWeek[] }

export async function fetchWeekBudget(date: string): Promise<WeekBudget> {
  return json(await authFetch(`/tracking/week?date=${date}`));
}

export async function fetchKcalHistory(weeks = 4): Promise<KcalHistory> {
  return json(await authFetch(`/tracking/kcal-history?weeks=${weeks}`));
}
export interface BodyProfile {
  sex: Sex | null;
  birth_year: number | null;
  height_cm: number | null;
  activity: Activity;
  goal_weight_kg: number | null;
  weekly_loss_kg: number;
  kcal_target_override: number | null;
}
export interface BodyProfileOut extends BodyProfile {
  current_weight_kg: number | null;
  targets: Targets | null;
  meal_targets: Record<MealSlot, number> | null;
  weeks_to_goal: number | null;
  tdee_adjust_kcal: number;
  day_pace: DayPace | null;
  meal_split: MealSplit;
}

// Share of the day's kcal per meal in whole percents adding up to 100 (0 = skipped).
export type MealSplit = Record<MealSlot, number>;
export const DEFAULT_MEAL_SPLIT: MealSplit = { breakfast: 25, lunch: 30, dinner: 35, snack: 10 };

export async function saveMealSplit(split: MealSplit): Promise<BodyProfileOut> {
  return json(await authFetch("/tracking/meal-split", { method: "PUT", body: JSON.stringify(split) }));
}
export interface WeightPoint { logged_on: string; weight_kg: number }

// "Day pace" settings: times as "HH:MM". null on the profile = never set up.
export interface DayPace {
  enabled: boolean;
  day_start: string;
  day_end: string;
  breakfast_start: string;
  breakfast_end: string;
  lunch_start: string;
  lunch_end: string;
  dinner_start: string;
  dinner_end: string;
}

export const DEFAULT_DAY_PACE: DayPace = {
  enabled: false,
  day_start: "07:00",
  day_end: "22:00",
  breakfast_start: "07:00",
  breakfast_end: "09:00",
  lunch_start: "11:30",
  lunch_end: "13:30",
  dinner_start: "17:30",
  dinner_end: "19:30",
};

export async function saveDayPace(p: DayPace): Promise<BodyProfileOut> {
  return json(await authFetch("/tracking/pace", { method: "PUT", body: JSON.stringify(p) }));
}

// ---- Weight-loss journey ------------------------------------------------
export interface JourneyPoint { day: string; kg: number; assumed: boolean }
export interface JourneyMeasurement {
  ready: boolean;
  burn: number | null;
  avg_intake: number | null;
  kg_per_week: number | null;
  weighins: number;
  logged_days: number;
  span_days: number;
  window_start: string;
  window_end: string;
  needs_weighins: number;
  needs_logged_days: number;
  needs_span_days: number;
}
export interface JourneyMilestone {
  kg: number;
  plan_date: string | null;
  projected_date: string | null;
  reached_on: string | null;
}
export interface JourneyCheckin {
  week_start: string;
  week_end: string;
  trend_change_kg: number | null;
  plan_change_kg: number;
  avg_intake: number | null;
  logged_days: number;
  measured_burn: number | null;
  formula_burn: number;
  current_adjust: number;
  suggested_adjust: number | null;
  current_target_kcal: number | null;
  suggested_target_kcal: number | null;
}
// Burn minus intake on logged days since the first weigh-in; off days never erase banked days.
export interface JourneyBalance {
  banked: number;
  given_back: number;
  net: number;
  net_kg: number;
  logged_days: number;
  unlogged_days: number;
  off_days: number;
  weeks: { week_start: string; net: number; logged_days: number }[];
}
export interface Journey {
  start: JourneyPoint | null;
  goal_kg: number | null;
  pace_kg_week: number;
  trend_now_kg: number | null;
  formula_burn: number | null;
  calibrated_burn: number | null;
  tdee_adjust_kcal: number;
  target_kcal: number | null;
  measurement: JourneyMeasurement | null;
  plan: JourneyPoint[];
  expected: JourneyPoint[];
  projection: JourneyPoint[];
  weights: JourneyPoint[];
  trend: JourneyPoint[];
  milestones: JourneyMilestone[];
  plan_goal_date: string | null;
  projected_goal_date: string | null;
  checkin: JourneyCheckin | null;
  motivation: JourneyMotivation | null;
  balance: JourneyBalance | null;
}
// Stamps (earned once, dated), streaks, records and last week's postcard.
export interface JourneyStamp {
  id: string;            // kg_1, kg_5, pct_10, halfway, goal, log_7, weigh_4, budget_1 …
  kind: "weight" | "habit";
  value: number;
  earned_on: string | null;
  target_kg: number | null;
}
export interface JourneyStreak { current: number; best: number; alive: boolean }
export interface JourneyPostcard {
  week_start: string;
  week_end: string;
  trend_change_kg: number | null;
  lost_total_kg: number | null;
  logged_days: number;
  on_target_days: number;
  best_day: string | null;
  balance: number | null;
  goal_date: string | null;
  goal_date_week_before: string | null;
  stamps: string[];
}
export interface JourneyMotivation {
  stamps: JourneyStamp[];
  log_streak: JourneyStreak;
  weigh_streak: JourneyStreak;
  budget_streak: JourneyStreak;
  lowest: JourneyPoint | null;
  best_week_start: string | null;
  best_week_kg: number | null;
  progress: number | null;
  postcard: JourneyPostcard | null;
}

export async function fetchJourney(): Promise<Journey> {
  return json(await authFetch("/tracking/journey"));
}

export async function acceptCheckin(): Promise<BodyProfileOut> {
  return json(await authFetch("/tracking/checkin/accept", { method: "POST" }));
}

export async function dismissCheckin(): Promise<void> {
  const res = await authFetch("/tracking/checkin/dismiss", { method: "POST" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export async function setCalibration(tdee_adjust_kcal: number): Promise<BodyProfileOut> {
  return json(await authFetch("/tracking/calibration", {
    method: "PUT",
    body: JSON.stringify({ tdee_adjust_kcal }),
  }));
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const b = await res.json(); if (b?.detail) msg = typeof b.detail === "string" ? b.detail : msg; } catch { /* keep status */ }
    throw new Error(msg);
  }
  return res.json();
}

export async function fetchDay(date: string): Promise<DayLog> {
  return json(await authFetch(`/tracking/day?date=${date}`));
}

export async function fetchDayKcal(start: string, end: string): Promise<Record<string, number>> {
  return json(await authFetch(`/tracking/days?start=${start}&end=${end}`));
}

export async function parseFood(text: string, files: File[], slot: MealSlot): Promise<FoodDraft> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  const fd = new FormData();
  fd.append("text", text);
  fd.append("slot", slot);
  fd.append("locale", activeLocale());
  for (const f of files) fd.append("files", await toJpeg(f), "food.jpg");
  return json(await fetch(`${BASE}/tracking/parse`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: fd,
  }));
}

export type EntrySource = "text" | "photo" | "manual" | "search" | "barcode";

export async function logFoods(body: {
  eaten_on: string;
  slot: MealSlot;
  source: EntrySource;
  foods?: DraftItem[];
  manual?: Totals;
  title?: string;
}): Promise<FoodEntry[]> {
  return json(await authFetch("/tracking/entries", { method: "POST", body: JSON.stringify(body) }));
}

export async function updateFoodEntry(
  id: string,
  patch: { amount?: number; unit?: string; slot?: MealSlot },
): Promise<FoodEntry> {
  return json(await authFetch(`/tracking/entries/${id}`, { method: "PATCH", body: JSON.stringify(patch) }));
}

// Rename a food and/or add a unit; rewrites every logged entry and favourite with it.
export async function editFood(
  key: string,
  change: { name?: string; unit?: string; grams?: number },
): Promise<{ food: Food; entries: number; converted: number }> {
  return json(await authFetch("/tracking/foods/edit", { method: "PUT", body: JSON.stringify({ key, ...change }) }));
}

export async function deleteFoodEntry(id: string): Promise<void> {
  const res = await authFetch(`/tracking/entries/${id}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

export async function searchFoods(q: string, signal?: AbortSignal): Promise<FoodHit[]> {
  const qs = new URLSearchParams({ q, locale: activeLocale() }).toString();
  return json(await authFetch(`/tracking/foods/search?${qs}`, { signal }));
}

export async function fetchRecentFoods(): Promise<FoodHit[]> {
  return json(await authFetch("/tracking/foods/recent"));
}

export async function fetchFavorites(): Promise<FoodHit[]> {
  return json(await authFetch("/tracking/favorites"));
}

export async function saveFavorite(food: Food, amount: number, unit: string): Promise<FoodHit> {
  return json(await authFetch("/tracking/favorites", {
    method: "PUT",
    body: JSON.stringify({ food, amount, unit }),
  }));
}

export async function deleteFavorite(key: string): Promise<void> {
  const res = await authFetch(`/tracking/favorites?key=${encodeURIComponent(key)}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
}

// null = the product isn't in Open Food Facts (or has no energy value).
export async function lookupBarcode(code: string): Promise<FoodHit | null> {
  const res = await authFetch(`/tracking/barcode/${encodeURIComponent(code)}`);
  if (res.status === 404) return null;
  return json(res);
}

// A product typed in from its label; nutrition per 100 g (or ml).
export interface CustomFoodIn {
  barcode?: string;
  name: string;
  brand?: string;
  kcal: number;
  protein_g: number;
  carbs_g: number;
  fat_g: number;
  package_g?: number;
  serving_g?: number;
  liquid: boolean;
}

export async function createCustomFood(body: CustomFoodIn): Promise<FoodHit> {
  return json(await authFetch("/tracking/foods/custom", { method: "POST", body: JSON.stringify(body) }));
}

export async function fetchBodyProfile(): Promise<BodyProfileOut> {
  return json(await authFetch("/tracking/profile"));
}

export async function saveBodyProfile(p: BodyProfile): Promise<BodyProfileOut> {
  return json(await authFetch("/tracking/profile", { method: "PUT", body: JSON.stringify(p) }));
}

// The targets these values would give — nothing is saved (goal form's live calculator).
export async function previewBodyProfile(
  p: BodyProfile, current_weight_kg: number | null, signal?: AbortSignal,
): Promise<BodyProfileOut> {
  return json(await authFetch("/tracking/profile/preview", {
    method: "POST",
    body: JSON.stringify({ ...p, current_weight_kg }),
    signal,
  }));
}

export async function fetchWeights(days = 90): Promise<WeightPoint[]> {
  return json(await authFetch(`/tracking/weight?days=${days}`));
}

export async function saveWeight(logged_on: string, weight_kg: number): Promise<WeightPoint> {
  return json(await authFetch("/tracking/weight", {
    method: "PUT",
    body: JSON.stringify({ logged_on, weight_kg }),
  }));
}
