import { useTranslation } from "react-i18next";
import { Coins, FileText, Languages, LogOut, PlayCircle, ShieldCheck, Wrench } from "lucide-react";
import { LANG_STORAGE_KEY } from "../i18n";
import { List, ListRow, ListRowText, Modal, Select } from "./ui";

export interface AccountMenuProps {
  open: boolean;
  onClose: () => void;
  credits: number | null;
  isAdmin: boolean;
  onReplayTour: () => void;
  onLegal: (doc: "privacy" | "terms") => void;
  onAdmin: () => void;
  onSignOut: () => void;
}

// Everything that used to crowd the header and footer: credits, language,
// the guide, legal pages, admin and signing out.
export default function AccountMenu({
  open, onClose, credits, isAdmin, onReplayTour, onLegal, onAdmin, onSignOut,
}: AccountMenuProps) {
  const { t, i18n } = useTranslation();
  const then = (action: () => void) => () => { onClose(); action(); };

  return (
    <Modal open={open} onClose={onClose} title={t("nav.account")} className="account-menu">
      <List>
        {credits !== null && (
          <ListRow>
            <Coins size={20} className={credits <= 5 ? "account-icon account-icon-low" : "account-icon"} aria-hidden />
            <ListRowText
              title={t("nav.creditsRemaining", { balance: credits.toFixed(1) })}
              subtitle={credits <= 0 ? t("nav.creditsOut") : t("nav.creditsTooltip", { balance: credits.toFixed(1) })}
            />
          </ListRow>
        )}
        <ListRow>
          <Languages size={20} className="account-icon" aria-hidden />
          <ListRowText title={t("nav.language")} />
          <Select
            className="account-lang"
            value={i18n.language.startsWith("sv") ? "sv" : "en"}
            onChange={(v) => {
              localStorage.setItem(LANG_STORAGE_KEY, v);
              void i18n.changeLanguage(v);
            }}
            options={[
              { value: "en", label: "English" },
              { value: "sv", label: "Svenska" },
            ]}
            aria-label={t("nav.language")}
          />
        </ListRow>
        <ListRow onClick={then(onReplayTour)}>
          <PlayCircle size={20} className="account-icon" aria-hidden />
          <ListRowText title={t("nav.replayTour")} />
        </ListRow>
        <ListRow onClick={then(() => onLegal("privacy"))}>
          <ShieldCheck size={20} className="account-icon" aria-hidden />
          <ListRowText title={t("nav.privacy")} />
        </ListRow>
        <ListRow onClick={then(() => onLegal("terms"))}>
          <FileText size={20} className="account-icon" aria-hidden />
          <ListRowText title={t("nav.terms")} />
        </ListRow>
        {isAdmin && (
          <ListRow onClick={then(onAdmin)}>
            <Wrench size={20} className="account-icon" aria-hidden />
            <ListRowText title="Admin" />
          </ListRow>
        )}
        <ListRow onClick={then(onSignOut)} className="account-signout">
          <LogOut size={20} aria-hidden />
          <ListRowText title={t("nav.signOut")} />
        </ListRow>
      </List>
    </Modal>
  );
}
