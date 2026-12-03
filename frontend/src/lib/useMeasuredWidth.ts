import { useLayoutEffect, useRef, useState } from "react";

// The rendered width of an element, kept current on resize. Charts draw at this
// width so their text stays at its real pixel size instead of scaling down.
export function useMeasuredWidth<T extends HTMLElement>(initial = 640, min = 280) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(initial);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.max(min, Math.round(entry.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [min]);
  return [ref, width] as const;
}
