import type { InputHTMLAttributes } from "react";

export interface SliderProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "value" | "onChange"> {
  value: number;
  onChange: (value: number) => void;
}

// A range input in the app's colours; min/max/step pass straight through.
export function Slider({ value, onChange, className, ...rest }: SliderProps) {
  return (
    <input
      type="range"
      className={["slider", className].filter(Boolean).join(" ")}
      value={value}
      onChange={(e) => onChange(Number(e.target.value))}
      {...rest}
    />
  );
}
