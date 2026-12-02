import { useEffect, useState } from "react";
import { Minus, Plus } from "lucide-react";

export interface StepperProps {
  value: number;
  onChange: (value: number) => void;
  step: number;
  min?: number;
  decreaseLabel: string;
  increaseLabel: string;
  "aria-label"?: string;
}

// − [number] + with free typing (comma or dot decimals). The text is kept
// locally so a half-typed "1," isn't clobbered by re-rendering the number.
export function Stepper({
  value, onChange, step, min = 0, decreaseLabel, increaseLabel, "aria-label": ariaLabel,
}: StepperProps) {
  const [text, setText] = useState(String(value));
  useEffect(() => {
    setText((t) => (Number(t.replace(",", ".")) === value ? t : String(value).replace(".", ",")));
  }, [value]);

  const bump = (dir: 1 | -1) => {
    const next = Math.round((value + dir * step) / step) * step;
    onChange(Math.max(min || step, Number(next.toFixed(2))));
  };

  return (
    <div className="stepper">
      <button type="button" className="stepper-btn" onClick={() => bump(-1)} aria-label={decreaseLabel}
        disabled={value <= (min || step)}>
        <Minus size={18} />
      </button>
      <input
        className="stepper-input"
        inputMode="decimal"
        value={text}
        aria-label={ariaLabel}
        onChange={(e) => {
          const t = e.target.value.replace(/[^\d.,]/g, "");
          setText(t);
          const n = Number(t.replace(",", "."));
          if (n > 0) onChange(n);
        }}
        onFocus={(e) => e.target.select()}
      />
      <button type="button" className="stepper-btn" onClick={() => bump(1)} aria-label={increaseLabel}>
        <Plus size={18} />
      </button>
    </div>
  );
}
