import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Camera } from "lucide-react";
import { Button, Input } from "./ui";

// Live camera scan of EAN/UPC barcodes (ZXing, loaded on demand so the main
// bundle stays small). Fallbacks for when the camera can't be used: a photo of
// the barcode, or typing the digits.
export default function BarcodeScanner({ onDetected }: { onDetected: (code: string) => void }) {
  const { t } = useTranslation();
  const videoRef = useRef<HTMLVideoElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const detectedRef = useRef(onDetected);
  const doneRef = useRef(false);
  const [cameraFailed, setCameraFailed] = useState(false);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const [manual, setManual] = useState("");

  detectedRef.current = onDetected;

  function finish(code: string) {
    if (doneRef.current) return;
    doneRef.current = true;
    detectedRef.current(code);
  }

  useEffect(() => {
    let controls: { stop: () => void } | null = null;
    let cancelled = false;
    void (async () => {
      try {
        const { BrowserMultiFormatOneDReader } = await import("@zxing/browser");
        if (cancelled || !videoRef.current) return;
        const reader = new BrowserMultiFormatOneDReader();
        controls = await reader.decodeFromConstraints(
          { video: { facingMode: { ideal: "environment" } } },
          videoRef.current,
          (result) => {
            if (result) {
              controls?.stop();
              finish(result.getText());
            }
          },
        );
        if (cancelled) controls.stop();
      } catch {
        if (!cancelled) setCameraFailed(true);
      }
    })();
    return () => {
      cancelled = true;
      controls?.stop();
    };
  }, []);

  async function fromPhoto(file: File) {
    setPhotoError(null);
    const url = URL.createObjectURL(file);
    try {
      const { BrowserMultiFormatOneDReader } = await import("@zxing/browser");
      const result = await new BrowserMultiFormatOneDReader().decodeFromImageUrl(url);
      finish(result.getText());
    } catch {
      setPhotoError(t("today.noBarcodeInPhoto"));
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  const digits = manual.replace(/\D/g, "");

  return (
    <div className="col">
      {cameraFailed ? (
        <p className="muted">{t("today.cameraUnavailable")}</p>
      ) : (
        <div className="scanner">
          <video ref={videoRef} className="scanner-video" muted playsInline />
          <div className="scanner-aim" aria-hidden />
        </div>
      )}
      <p className="muted text-center">{t("today.scanHint")}</p>

      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void fromPhoto(f);
          e.target.value = "";
        }}
      />
      <Button variant="ghost" onClick={() => fileRef.current?.click()}>
        <Camera size={16} /><span className="ml-1">{t("today.barcodePhoto")}</span>
      </Button>
      {photoError && <p className="muted text-center">{photoError}</p>}

      <div className="row-2">
        <Input
          className="flex-1"
          inputMode="numeric"
          placeholder={t("today.barcodeDigits")}
          value={manual}
          onChange={(e) => setManual(e.target.value)}
          aria-label={t("today.barcodeDigits")}
        />
        <Button onClick={() => finish(digits)} disabled={digits.length < 8}>
          {t("today.lookUp")}
        </Button>
      </div>
    </div>
  );
}
