# Shopping tab in the bottom navigation (proposed 2026-12-11, awaiting Andreas's approval)

## Today
- The list is never saved: it is built on demand from the dinners on the calendar for a date range.
- Only way in the app: Plan tab → toolbar button "Inköpslista…" → a modal with a date-range picker
  (defaults to this Mon–Sun) → "Skapa" → the list shows inside the modal; closing it throws it away.
  Ticks and free-text extras ARE saved server-side (ticks per household + range key `start_end`,
  extras per Mon–Sun week), so rebuilding the same range brings the ticks back.
- His real shop runs Thu–Wed (e.g. 11–17 Dec), so the Mon–Sun default never matches.
- The chat can show it any time (get_shopping_list).
- A dormant `/shopping` tab exists (`frontend/src/components/ShoppingList.tsx`, the old manual
  shopping page, hidden from the nav, kept on purpose; don't delete).
- Code: list modal + build/tick/extras logic in `frontend/src/components/MealPlan.tsx`
  (generateShoppingForRange, toggleShopChecked, extras, render ~line 1220-1330); tabs, icons and
  routes in `frontend/src/App.tsx` (TABS, TAB_ICONS, PATH_TO_TAB, mobile-nav).

## Proposal
1. New bottom-nav tab "Handla" / "Shopping" (cart icon) between Plan and Hushåll: 5 tabs.
2. It opens straight onto the list, already built, no button press. Range = the last range built
   (on this device), else today → today+6. Arrows step the range by 7 days; tapping the dates opens
   the existing range picker.
3. Same list as the Plan modal: store sections, ticks, extras, "(N g)", the same API calls.
   Extract the list body from MealPlan.tsx into one shared component used by both (the Plan
   modal keeps working; no duplicate logic).
4. Route `/handla`? No: reuse the `shopping` tab id + `/shopping` path for the new screen; the old
   dormant ShoppingList.tsx stays in the repo but is no longer routed (or route it at /shopping/old).
   Decide with Andreas.
5. Chat navigation intent `tab: "shopping"` then lands on the new screen.
6. Section order per store (asked by Andreas 2026-12-11): an "Ändra ordning" / "Reorder" button on
   the Handla screen opens all 19 sections (Swedish/English labels) with up/down buttons (no drag
   library); save writes the full order through the existing `PUT /shopping-lists/store-layout`
   (per household, `hearth.store_layout`, already used by list ordering in `backend/api/shopping.py`:
   layout index wins, else the default walking order from `backend/api/store_sections.py`).
   "Återställ" resets to the default walking order (PUT the SECTIONS order). Shared by the household,
   so his fiancée sees the same order. Stale English rows from the old category names, if any, are
   harmless (no line carries them) but the save replaces them. Check `GET /store-layout` returns
   [] for his household before assuming the default shows.

## Verification
- Lane 1: tsc + vite build; backend: a pytest that a saved layout reorders sections (layout index beats default order) and an unknown section id in the PUT is rejected (add that validation against SECTION_IDS).
- Lane 2 (test-flow `shopping-tab.md`): phone width, tap Handla, list shows 11–17 Dec with sections,
  tick survives reload, arrows move a week, extras add/remove, Plan modal still works.
