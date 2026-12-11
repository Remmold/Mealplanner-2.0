import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Users } from "lucide-react";
import { Button, Card, ErrorBanner } from "../components/ui";
import { joinHouseholdByToken, previewInvite } from "../lib/auth-api";
import type { InvitePreview, Locale } from "../lib/auth-api";
import { dataChanged } from "../api";
import { useAuth } from "./AuthProvider";

interface Props {
  token: string;
  locale: Locale;
  // Called once the invite is used, declined or no longer valid.
  onDone: () => void;
}

// Shown when someone who already has a household opens an invite link:
// joining moves them over, so they confirm what that means first.
export default function SwitchHouseholdPrompt({ token, locale, onDone }: Props) {
  const { t } = useTranslation();
  const { refreshMe } = useAuth();
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    previewInvite(token)
      .then(setPreview)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [token]);

  async function handleJoin() {
    setBusy(true);
    setError(null);
    try {
      await joinHouseholdByToken(token, locale, true);
      onDone();
      await refreshMe();
      dataChanged("*");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  const name = preview?.household_name ?? "";

  return (
    <div className="auth-shell">
      <div className="brand auth-brand">
        <span className="brand-mark">Mealplanner</span>
        <span className="brand-tag">{t("nav.brandTag")}</span>
      </div>

      <Card className="auth-card">
        {error && <ErrorBanner>{error}</ErrorBanner>}

        {!preview && !error && <p className="muted">{t("household.switchLoading")}</p>}

        {!preview && error && (
          <Button variant="primary" block onClick={onDone}>
            {t("household.switchContinue")}
          </Button>
        )}

        {preview?.already_member && (
          <>
            <p className="text-center">{t("household.switchAlreadyMember", { name })}</p>
            <Button variant="primary" block onClick={onDone}>
              {t("household.switchContinue")}
            </Button>
          </>
        )}

        {preview && !preview.already_member && (
          <>
            <h2 className="text-center">{t("household.switchTitle", { name })}</h2>
            <p className="small">
              {t("household.switchLeave", { current: preview.current_household_name ?? "" })}
            </p>
            {preview.recipes_to_move > 0 && (
              <p className="small">{t("household.switchRecipes", { count: preview.recipes_to_move })}</p>
            )}
            <p className="small muted">{t("household.switchCredits", { name })}</p>
            {preview.blocked_reason && <ErrorBanner>{preview.blocked_reason}</ErrorBanner>}

            <div className="mt-4 auth-actions">
              <Button variant="ghost" onClick={onDone} disabled={busy}>
                {t("household.switchNotNow")}
              </Button>
              <Button
                variant="primary"
                onClick={handleJoin}
                disabled={busy || !!preview.blocked_reason}
                className="flex-1"
              >
                <Users size={16} />
                <span className="ml-2">{busy ? t("household.joining") : t("household.switchConfirm", { name })}</span>
              </Button>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
