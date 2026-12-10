import { type ReactNode, useEffect, useState } from "react";
import { Plus } from "lucide-react";

export interface SpeedDialOption {
  key: string;
  label: string;
  icon: ReactNode;
  onSelect: () => void;
}

export interface SpeedDialProps {
  // Asked above the fanned-out options, e.g. "What do you want to add?".
  question: string;
  // Up to four options; they fan out in an arc above the button.
  options: SpeedDialOption[];
  label: string;
  closeLabel: string;
  className?: string;
}

// A round floating "+" that fans its options out in an arc when tapped.
export function SpeedDial({ question, options, label, closeLabel, className }: SpeedDialProps) {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className={["speed-dial", open && "speed-dial-open", className].filter(Boolean).join(" ")}>
      <div className="speed-dial-backdrop" onClick={() => setOpen(false)} aria-hidden />
      <div className="speed-dial-anchor">
        <p className="speed-dial-question" aria-hidden={!open}>{question}</p>
        {options.map((o, i) => (
          <button
            key={o.key}
            type="button"
            className={`speed-dial-option speed-dial-option-${i}`}
            tabIndex={open ? 0 : -1}
            aria-hidden={!open}
            onClick={() => { setOpen(false); o.onSelect(); }}
          >
            <span className="speed-dial-option-icon">{o.icon}</span>
            <span className="speed-dial-option-label">{o.label}</span>
          </button>
        ))}
        <button
          type="button"
          className="speed-dial-main"
          aria-expanded={open}
          aria-label={open ? closeLabel : label}
          onClick={() => setOpen((v) => !v)}
        >
          <Plus size={28} />
        </button>
      </div>
    </div>
  );
}
