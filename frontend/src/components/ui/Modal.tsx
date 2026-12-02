import { type ReactNode, useEffect } from "react";
import { ChevronLeft, X } from "lucide-react";
import { IconButton } from "./IconButton";

type ModalVariant = "default" | "sheet";

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title?: ReactNode;
  children: ReactNode;
  className?: string;
  // "sheet": full screen on phones, a tall panel on desktop; for multi-step flows.
  variant?: ModalVariant;
  // Shows a back arrow before the title (multi-step sheets).
  onBack?: () => void;
  backLabel?: string;
}

export function Modal({
  open, onClose, title, children, className, variant = "default", onBack, backLabel = "Back",
}: ModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className={variant === "sheet" ? "modal-backdrop modal-backdrop-sheet" : "modal-backdrop"} onClick={onClose}>
      <div
        className={["modal", variant === "sheet" && "modal-sheet", className].filter(Boolean).join(" ")}
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
      >
        {title != null && (
          <div className="modal-header">
            {onBack && (
              <IconButton onClick={onBack} aria-label={backLabel}>
                <ChevronLeft size={18} />
              </IconButton>
            )}
            <h3 className="flex-1">{title}</h3>
            <IconButton onClick={onClose} aria-label="Close">
              <X size={16} />
            </IconButton>
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
