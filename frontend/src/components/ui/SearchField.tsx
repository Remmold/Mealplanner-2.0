import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";
import { Search, X } from "lucide-react";

export interface SearchFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "onChange"> {
  value: string;
  onChange: (value: string) => void;
  clearLabel: string;
  // Extra control inside the field's right edge (e.g. a barcode button).
  trailing?: ReactNode;
}

export const SearchField = forwardRef<HTMLInputElement, SearchFieldProps>(function SearchField(
  { value, onChange, clearLabel, trailing, className, ...rest },
  ref,
) {
  return (
    <div className={["search-field", className].filter(Boolean).join(" ")}>
      <Search size={18} className="search-field-icon" aria-hidden />
      <input
        ref={ref}
        type="search"
        className="search-field-input"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...rest}
      />
      {value && (
        <button type="button" className="search-field-btn" onClick={() => onChange("")} aria-label={clearLabel}>
          <X size={16} />
        </button>
      )}
      {trailing}
    </div>
  );
});
