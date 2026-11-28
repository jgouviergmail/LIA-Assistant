'use client';

/**
 * AnalysisSettingsForm — the person's own switches of the inbox analysis: ONE form behind two
 * doors (L10c, 2026-11-25), the panel's dialog in « Tools › Mail » and the settings' section.
 *
 * Turning the analysis off is always possible, whatever the operator's switch says: nothing is
 * read or billed until it is turned on again, and what was analysed stays. Whether the beginning
 * of a mail's first document is read with it is the person's choice too (the operator's ceiling
 * above it). Each switch saves its own change and says it is at work while it does, keeping its
 * focus (`busy`); a refusal is said in the Tools' words. The senders the person classed are
 * listed, each rule forgotten in one click — the mails it classed keep their category.
 */
import { useId, useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { useMailAnalysisRules } from '@/hooks/useMailAnalysisRules';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Tags, Trash2 } from '@/lib/icons';
import type { MailAnalysisAct } from '@/types/mail-analysis';

import { refusalWords } from './refusal-words';

const PREFIX = 'workbench.mail.analysis';

/** What a door hands the form: the person's two switches, and how each is changed. */
export interface AnalysisSwitches {
  enabled: boolean;
  attachmentText: boolean;
  /** A change is on its way: both switches say they are at work. */
  switching: boolean;
  setEnabled: (enabled: boolean) => Promise<MailAnalysisAct>;
  setAttachmentText: (read: boolean) => Promise<MailAnalysisAct>;
}

export function SettingSwitch({
  label,
  hint,
  checked,
  busy,
  onChange,
}: {
  label: string;
  hint: string;
  checked: boolean;
  busy: boolean;
  onChange: (checked: boolean) => void;
}) {
  const id = useId();
  return (
    <div className="flex items-start gap-3">
      <Switch
        id={id}
        aria-labelledby={`${id}-label`}
        aria-describedby={`${id}-hint`}
        checked={checked}
        busy={busy}
        onCheckedChange={onChange}
        className="mt-0.5"
      />
      <div className="min-w-0 space-y-1">
        <Label id={`${id}-label`} htmlFor={id}>
          {label}
        </Label>
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          {hint}
        </p>
      </div>
    </div>
  );
}

/** The senders the person classed, each rule forgotten in one click. */
function SenderRules({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng);
  const { rules, loading, error, remove } = useMailAnalysisRules(true);
  const [forgetting, setForgetting] = useState<string | null>(null);
  const headingId = useId();
  const forget = async (ruleId: string) => {
    if (forgetting !== null) return;
    setForgetting(ruleId);
    const outcome = await remove(ruleId);
    setForgetting(null);
    if (!outcome.done) toast.error(refusalWords(t, outcome.error));
  };
  let body;
  if (loading) {
    body = <p className="text-sm text-muted-foreground">{t('common.loading')}</p>;
  } else if (error && rules.length === 0) {
    body = <p className="text-sm text-destructive">{t(`${PREFIX}.rules.error`)}</p>;
  } else if (rules.length === 0) {
    body = <p className="text-sm text-muted-foreground">{t(`${PREFIX}.rules.empty`)}</p>;
  } else {
    body = (
      <ul className="divide-y rounded-lg border">
        {rules.map(rule => (
          <li key={rule.id} className="flex items-center gap-2 py-1.5 pl-3 pr-1">
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm">{rule.sender_address}</span>
              <span className="block text-xs text-muted-foreground">
                {t(`${PREFIX}.categories.${rule.category}`)}
              </span>
            </span>
            <Button
              variant="ghost"
              size="icon"
              className="text-destructive"
              aria-label={t(`${PREFIX}.rules.forget_name`, { sender: rule.sender_address })}
              title={t(`${PREFIX}.rules.forget`)}
              isLoading={forgetting === rule.id}
              onClick={() => void forget(rule.id)}
            >
              <Trash2 aria-hidden="true" />
            </Button>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <section className="space-y-2" aria-labelledby={headingId}>
      <h3 id={headingId} className="flex items-center gap-2 text-sm font-semibold">
        <Tags className="size-4 text-primary" aria-hidden="true" />
        {t(`${PREFIX}.rules.title`)}
      </h3>
      {body}
    </section>
  );
}

export function AnalysisSettingsForm({
  lng,
  switches,
  onTurnedOff,
}: {
  lng: Language;
  switches: AnalysisSwitches;
  /** The person turned the analysis off: the door says it and moves the focus, if it must. */
  onTurnedOff?: () => void;
}) {
  const { t } = useTranslation(lng);
  const said = (outcome: MailAnalysisAct): boolean => {
    if (outcome.done) return true;
    toast.error(refusalWords(t, outcome.error));
    return false;
  };
  const switchAnalysis = async (on: boolean) => {
    if (said(await switches.setEnabled(on)) && !on) onTurnedOff?.();
  };
  const switchDocument = async (read: boolean) => {
    said(await switches.setAttachmentText(read));
  };
  return (
    <div className="space-y-5">
      <SettingSwitch
        label={t(`${PREFIX}.setting_enabled`)}
        hint={t(`${PREFIX}.setting_enabled_hint`)}
        checked={switches.enabled}
        busy={switches.switching}
        onChange={on => void switchAnalysis(on)}
      />
      <SettingSwitch
        label={t(`${PREFIX}.setting_attachment`)}
        hint={t(`${PREFIX}.setting_attachment_hint`)}
        checked={switches.attachmentText}
        busy={switches.switching}
        onChange={read => void switchDocument(read)}
      />
      <SenderRules lng={lng} />
    </div>
  );
}
