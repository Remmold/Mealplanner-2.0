import type { HTMLAttributes, ReactNode } from "react";

export function List({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={["list", className].filter(Boolean).join(" ")} {...rest} />;
}

export interface ListRowProps extends HTMLAttributes<HTMLDivElement> {
  disabled?: boolean;
}

export function ListRow({ disabled = false, className, onClick, ...rest }: ListRowProps) {
  return (
    <div
      className={["list-row", disabled && "disabled", onClick && "list-row-action", className]
        .filter(Boolean).join(" ")}
      onClick={onClick}
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => {
        if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          e.currentTarget.click();
        }
      } : undefined}
      {...rest}
    />
  );
}

// Title over a muted subtitle; takes the row's free space.
export function ListRowText({ title, subtitle }: { title: ReactNode; subtitle?: ReactNode }) {
  return (
    <div className="list-row-text">
      <div className="list-row-title">{title}</div>
      {subtitle != null && <div className="list-row-sub">{subtitle}</div>}
    </div>
  );
}
