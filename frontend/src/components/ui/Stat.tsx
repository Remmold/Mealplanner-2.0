import type { ReactNode } from "react";

// A number over its label ("1 240" / "eaten").
export function Stat({ value, label, className }: { value: ReactNode; label: ReactNode; className?: string }) {
  return (
    <div className={["stat", className].filter(Boolean).join(" ")}>
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}
