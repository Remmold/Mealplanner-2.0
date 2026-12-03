// What this device has already celebrated/opened (stamps, postcards). Kept in
// localStorage: at worst a celebration shows once more on a second device.
const STAMPS = "mp.seenStamps";
const POSTCARD = "mp.postcardSeen";

export function seenStamps(): Set<string> | null {
  const raw = localStorage.getItem(STAMPS);
  return raw ? new Set(JSON.parse(raw) as string[]) : null;
}

export function markStampsSeen(ids: string[]) {
  const s = seenStamps() ?? new Set<string>();
  ids.forEach((id) => s.add(id));
  localStorage.setItem(STAMPS, JSON.stringify([...s]));
}

export const postcardSeen = (weekStart: string) => localStorage.getItem(POSTCARD) === weekStart;
export const markPostcardSeen = (weekStart: string) => localStorage.setItem(POSTCARD, weekStart);
