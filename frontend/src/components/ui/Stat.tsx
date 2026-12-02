import type { ReactNode } from "react";

export interface StatProps {
  value: ReactNode;
  label: ReactNode;
  className?: string;
  // Makes the whole stat a button (e.g. tap the goal to edit it).
  onClick?: () => void;
  "aria-label"?: string;
}

// A number over its label ("1 240" / "eaten").
export function Stat({ value, label, className, onClick, "aria-label": ariaLabel }: StatProps) {
  const cls = ["stat", onClick && "stat-action", className].filter(Boolean).join(" ");
  const body = (
    <>
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </>
  );
  return onClick ? (
    <button type="button" className={cls} onClick={onClick} aria-label={ariaLabel}>{body}</button>
  ) : (
    <div className={cls}>{body}</div>
  );
}
