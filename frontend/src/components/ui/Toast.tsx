import { useEffect, type ReactNode } from "react";
import { Check } from "lucide-react";

export interface ToastProps {
  message: ReactNode | null;
  onDone: () => void;
  ms?: number;
}

// Short confirmation pinned to the bottom of the screen; hides itself.
export function Toast({ message, onDone, ms = 2200 }: ToastProps) {
  useEffect(() => {
    if (message == null) return;
    const id = window.setTimeout(onDone, ms);
    return () => window.clearTimeout(id);
  }, [message, onDone, ms]);
  if (message == null) return null;
  return (
    <div className="toast" role="status">
      <Check size={16} />
      <span>{message}</span>
    </div>
  );
}
