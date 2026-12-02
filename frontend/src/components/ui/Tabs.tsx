import type { ReactNode } from "react";

export interface TabOption {
  value: string;
  label: ReactNode;
}

export interface TabsProps {
  value: string;
  onChange: (value: string) => void;
  options: TabOption[];
  className?: string;
  "aria-label"?: string;
}

// Segmented control: one row of equal-width tabs, the active one filled.
export function Tabs({ value, onChange, options, className, "aria-label": ariaLabel }: TabsProps) {
  return (
    <div className={["tabs", className].filter(Boolean).join(" ")} role="tablist" aria-label={ariaLabel}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={o.value === value}
          className={o.value === value ? "tab tab-active" : "tab"}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
