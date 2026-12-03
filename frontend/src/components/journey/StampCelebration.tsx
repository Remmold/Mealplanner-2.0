import { useTranslation } from "react-i18next";
import type { JourneyStamp } from "../../api";
import { useFormat } from "../../lib/journeyFormat";
import { Button } from "../ui";
import Stamp from "./Stamp";
import { stampTitle } from "./StampPass";

// A new stamp pressed onto the screen: it comes down large and tilted, lands
// with a small jolt and leaves an ink ring. No confetti.
export default function StampCelebration({ stamp, more, onOpen, onClose }: {
  stamp: JourneyStamp;
  more: number;
  onOpen: () => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const f = useFormat();
  return (
    <div className="modal-backdrop celebrate-backdrop" role="dialog" aria-modal="true"
      aria-label={t("journey.celebrateTitle")} onClick={onClose}>
      <div className="celebrate" onClick={(e) => e.stopPropagation()}>
        <p className="celebrate-kicker">{t("journey.celebrateTitle")}</p>
        <div className="celebrate-stamp">
          <span className="celebrate-bloom" />
          <Stamp stamp={stamp} size={200} />
        </div>
        <h2 className="celebrate-name">{stampTitle(stamp, t)}</h2>
        <p className="muted m-0">
          {stamp.earned_on && t("journey.celebrateWhen", { date: f.day(stamp.earned_on) })}
          {more > 0 && <> · {t("journey.celebrateMore", { count: more })}</>}
        </p>
        <div className="row-2 mt-4 celebrate-actions">
          <Button variant="ghost" onClick={onClose}>{t("journey.close")}</Button>
          <Button variant="primary" onClick={onOpen}>{t("journey.celebrateOpen")}</Button>
        </div>
      </div>
    </div>
  );
}
