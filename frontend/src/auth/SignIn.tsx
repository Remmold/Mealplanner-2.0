import { useState } from "react";
import type { FormEvent } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Mail } from "lucide-react";
import { supabase } from "../lib/supabase";
import { Button, Card, ErrorBanner, Field, Input } from "../components/ui";
import PrivacyPolicy from "../legal/PrivacyPolicy";
import TermsOfService from "../legal/TermsOfService";

interface Props {
  redirectTo?: string;
}

// Email sign-in: the email carries both a link and a code. The code matters
// for the iPhone home-screen app, which keeps its own login apart from Safari
// while email links always open in Safari.
export default function SignIn({ redirectTo }: Props) {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [legalOpen, setLegalOpen] = useState<"privacy" | "terms" | null>(null);

  const target = redirectTo ?? window.location.origin;
  const digits = code.replace(/\D/g, "");

  async function signInWithEmail(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const trimmed = email.trim();
    if (!trimmed) return;
    setSending(true);
    const { error: err } = await supabase.auth.signInWithOtp({
      email: trimmed,
      options: { emailRedirectTo: target },
    });
    setSending(false);
    if (err) {
      setError(err.message);
      return;
    }
    setSent(true);
  }

  async function signInWithCode(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setVerifying(true);
    const { error: err } = await supabase.auth.verifyOtp({
      email: email.trim(),
      token: digits,
      type: "email",
    });
    setVerifying(false);
    if (err) setError(t("signin.codeInvalid"));
  }

  return (
    <div className="auth-shell">
      <div className="brand auth-brand">
        <span className="brand-mark">Mealplanner</span>
        <span className="brand-tag">{t("nav.brandTag")}</span>
      </div>

      <Card className="auth-card">
        {error && <ErrorBanner>{error}</ErrorBanner>}

        {sent ? (
          <>
            <div className="text-center">
              <Mail size={28} className="auth-icon" />
              <h2 className="mt-3">{t("signin.checkInbox")}</h2>
              <p className="muted mt-2">
                <Trans i18nKey="signin.magicLinkSent" values={{ email }}>
                  We sent a sign-in link and a code to <strong>{email}</strong>.
                </Trans>
              </p>
            </div>
            <form onSubmit={signInWithCode} className="mt-3">
              <Field>
                <span>{t("signin.codeLabel")}</span>
                <Input
                  numeric
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="123456"
                />
              </Field>
              <Button
                type="submit"
                variant="primary"
                block
                disabled={verifying || digits.length < 6}
                className="mt-3"
              >
                {verifying ? t("signin.verifying") : t("signin.signInWithCode")}
              </Button>
              <Button variant="ghost" block className="mt-2" onClick={() => { setSent(false); setCode(""); }}>
                {t("signin.useOtherEmail")}
              </Button>
            </form>
          </>
        ) : (
          <>
            <form onSubmit={signInWithEmail}>
              <Field>
                <span>{t("signin.emailLabel")}</span>
                <Input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder={t("signin.emailPlaceholder")}
                  required
                  autoFocus
                />
              </Field>
              <Button
                type="submit"
                variant="primary"
                block
                disabled={sending || !email.trim()}
                className="mt-3"
              >
                {sending ? t("signin.sending") : t("signin.sendMagicLink")}
              </Button>
            </form>
          </>
        )}
      </Card>

      <p className="muted text-center auth-legal-foot">
        <Trans
          i18nKey="signin.legalFooter"
          components={{
            terms: <button type="button" className="link-button" onClick={() => setLegalOpen("terms")} />,
            privacy: <button type="button" className="link-button" onClick={() => setLegalOpen("privacy")} />,
          }}
        />
      </p>

      <PrivacyPolicy open={legalOpen === "privacy"} onClose={() => setLegalOpen(null)} />
      <TermsOfService open={legalOpen === "terms"} onClose={() => setLegalOpen(null)} />
    </div>
  );
}
