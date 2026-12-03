// "You've lost the weight of …": everyday things by weight, lightest first.
export const THINGS: { kg: number; sv: string; en: string }[] = [
  { kg: 0.5, sv: "ett paket smör", en: "a pack of butter" },
  { kg: 1, sv: "en liter mjölk", en: "a litre of milk" },
  { kg: 2, sv: "en påse mjöl", en: "a bag of flour" },
  { kg: 4, sv: "en huskatt", en: "a house cat" },
  { kg: 6, sv: "ett bowlingklot", en: "a bowling ball" },
  { kg: 8, sv: "en stor vattenmelon", en: "a big watermelon" },
  { kg: 10, sv: "ett bildäck", en: "a car tyre" },
  { kg: 15, sv: "en flyttkartong full med böcker", en: "a moving box full of books" },
  { kg: 20, sv: "en packad resväska", en: "a packed suitcase" },
  { kg: 25, sv: "en säck cement", en: "a sack of cement" },
  { kg: 30, sv: "en golden retriever", en: "a golden retriever" },
  { kg: 45, sv: "en diskmaskin", en: "a dishwasher" },
  { kg: 60, sv: "ett kylskåp", en: "a fridge" },
  { kg: 70, sv: "en tvättmaskin", en: "a washing machine" },
];

// The heaviest thing at or under `lost` kg, and the next one up.
export function comparison(lost: number, lang: string) {
  const name = (x: (typeof THINGS)[number]) => (lang.startsWith("sv") ? x.sv : x.en);
  const reached = [...THINGS].reverse().find((x) => x.kg <= lost + 1e-9);
  const next = THINGS.find((x) => x.kg > lost + 1e-9);
  return {
    now: reached ? { kg: reached.kg, name: name(reached) } : null,
    next: next ? { kg: next.kg, name: name(next) } : null,
  };
}
