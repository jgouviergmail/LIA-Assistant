'use client';

/**
 * The person's own phone number — declared, then verified by a call (phone as
 * a channel, lots 1-2-5).
 *
 * LIA may call the account holder WITHOUT a confirmation card only on a number
 * they declared here and then heard LIA read a code on. So the section is the
 * whole identity contract, in three panels:
 *
 *  - the number, shown WHOLE and editable — a masked number cannot be checked
 *    for the typo that would send the owner's context to a stranger;
 *  - the verification: a button places the call, and the code field appears
 *    only while a spoken code is pending (a field that is always there invites
 *    a guess);
 *  - the call mode (ADR-301): Live — the voice hands every request to the
 *    chat, which acts in the conversation — or Live direct — the voice reads
 *    LIA's tools itself and the call is relayed at its end;
 *  - the switch that decides whether an owner call carries the chat's context
 *    beyond free/busy — shown under Live direct alone, since a Live call
 *    reads nothing itself — and the domains a voice may read, ALWAYS shown:
 *    they govern every direct voice surface, the browser's direct session
 *    included (ADR-300 wave 4), whatever mode the phone runs in.
 *
 * A refusal is the backend's own translated sentence, attached to the field it
 * concerns (`aria-invalid` + `role="alert"`), never a generic toast.
 */

import { useState, type FormEvent } from 'react';
import { CheckCircle2, PhoneCall, Smartphone } from '@/lib/icons';

import { useTranslation } from '@/i18n/client';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { usePressedButton, type PressedButtonProps } from '@/hooks/usePressedButton';
import { capabilityAvailable } from '@/lib/capability-availability';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { LeavingButton } from '@/components/ui/leaving-button';
import { Input } from '@/components/ui/input';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Switch } from '@/components/ui/switch';
import { CallModeField } from '@/components/settings/CallModeField';
import { SettingsSection } from '@/components/settings/SettingsSection';
import {
  useTelephonyIdentity,
  type UseTelephonyIdentityReturn,
} from '@/hooks/useTelephonyIdentity';
import type { TelephonyIdentity } from '@/types/telephony';
import type { BaseSettingsProps } from '@/types/settings';
import type { Language } from '@/i18n/settings';

/** A section action: `null` on success, the backend's sentence on refusal. */
type Refusal = string | null;

const DEFAULT_CODE_LIFETIME_SECONDS = 600;

/** A form's submit is the press of its submit button: one door for a click and for Enter. */
function submitThrough(event: FormEvent, submit: PressedButtonProps): void {
  event.preventDefault();
  submit.onClick();
}

// ---------------------------------------------------------------------------
// 1. The number, whole
// ---------------------------------------------------------------------------

interface NumberPanelProps {
  lng: Language;
  identity: TelephonyIdentity;
  busy: boolean;
  onSave: (raw: string) => Promise<Refusal>;
  onClear: () => Promise<Refusal>;
}

function NumberPanel({ lng, identity, busy, onSave, onClear }: NumberPanelProps) {
  const { t } = useTranslation(lng);
  // Every change of the section raises `busy`: only the button pressed says it is on its way.
  const press = usePressedButton<'save' | 'remove'>(busy);
  // `null` = untouched: the field then shows the server's normalised form
  // (« 06 12… » typed comes back as E.164), and a save that succeeds returns
  // to it — no effect needed to mirror a prop into state.
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState<Refusal>(null);
  const value = draft ?? identity.phone_number ?? '';

  const save = async () => {
    const refusal = await onSave(value.trim());
    setError(refusal);
    if (!refusal) setDraft(null);
  };

  const clear = async () => {
    const refusal = await onClear();
    setError(refusal);
    if (!refusal) setDraft(null);
  };

  // A click on Save and Enter in the field reach the form alike, which presses Save. The busy
  // Save cancels its own click, Enter's implicit one included; the press refuses a submit that
  // reaches the form otherwise while the section is busy, or with no number to save — said,
  // never disabled: removing the number empties the field and hands the keyboard to Save.
  const saving = press('save', save, !value.trim());

  return (
    <form onSubmit={event => submitThrough(event, saving)} className="space-y-2" noValidate>
      <Input
        id="telephony-identity-number"
        label={t('settings.telephony.identity.number_label')}
        type="tel"
        inputMode="tel"
        autoComplete="tel"
        placeholder={t('settings.telephony.identity.number_placeholder')}
        value={value}
        onChange={event => {
          setDraft(event.target.value);
          setError(null);
        }}
        error={error ?? undefined}
        // Read-only, never disabled, while busy: the focused field keeps the keyboard.
        readOnly={busy}
      />
      <p className="text-xs text-muted-foreground">
        {t('settings.telephony.identity.number_help')}
      </p>
      <div className="flex flex-col gap-2 sm:flex-row">
        <Button
          type="submit"
          size="sm"
          isLoading={saving.isLoading}
          aria-disabled={saving['aria-disabled']}
        >
          {t('common.save')}
        </Button>
        {identity.phone_number && (
          <LeavingButton type="button" size="sm" variant="destructive" {...press('remove', clear)}>
            {t('settings.telephony.identity.remove')}
          </LeavingButton>
        )}
      </div>
    </form>
  );
}

/** Under the operator's switch: the number the person stored, and the way to take it back. */
function StoredNumber({
  lng,
  identity,
  busy,
  onClear,
}: Pick<NumberPanelProps, 'lng' | 'identity' | 'busy' | 'onClear'>) {
  const { t } = useTranslation(lng);
  const [error, setError] = useState<Refusal>(null);
  return (
    <div className="space-y-2">
      <Input
        id="telephony-identity-number"
        label={t('settings.telephony.identity.number_label')}
        type="tel"
        value={identity.phone_number ?? ''}
        error={error ?? undefined}
        readOnly
      />
      <Button
        type="button"
        size="sm"
        variant="destructive"
        isLoading={busy}
        onClick={() => void onClear().then(setError)}
      >
        {t('settings.telephony.identity.remove')}
      </Button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2. The verification: a call, then a code
// ---------------------------------------------------------------------------

interface VerificationPanelProps {
  lng: Language;
  identity: TelephonyIdentity;
  busy: boolean;
  codeExpiresInSeconds: number | null;
  onStart: () => Promise<Refusal>;
  onConfirm: (code: string) => Promise<Refusal>;
}

function VerifiedLine({ lng, verifiedAt }: { lng: Language; verifiedAt: string | null }) {
  const { t } = useTranslation(lng);
  const date = verifiedAt ? new Date(verifiedAt) : null;
  if (!date || Number.isNaN(date.getTime())) return null;
  return (
    <p className="text-xs text-muted-foreground">
      {t('settings.telephony.identity.verified_at', {
        date: date.toLocaleString(lng, { dateStyle: 'short', timeStyle: 'short' }),
      })}
    </p>
  );
}

function CodeForm({
  lng,
  busy,
  codeExpiresInSeconds,
  onStart,
  onConfirm,
}: Omit<VerificationPanelProps, 'identity'>) {
  const { t } = useTranslation(lng);
  // Every change of the section raises `busy`: only the button pressed says it is on its way.
  const press = usePressedButton<'confirm' | 'again'>(busy);
  const [code, setCode] = useState('');
  const [error, setError] = useState<Refusal>(null);
  const minutes = Math.max(
    1,
    Math.round((codeExpiresInSeconds ?? DEFAULT_CODE_LIFETIME_SECONDS) / 60)
  );

  const confirm = async () => {
    const refusal = await onConfirm(code.trim());
    setError(refusal);
    if (!refusal) setCode('');
  };

  // As for the number: the form presses Confirm, which refuses while the section is busy.
  const confirming = press('confirm', confirm);

  return (
    <form onSubmit={event => submitThrough(event, confirming)} className="space-y-2" noValidate>
      <p className="text-sm">{t('settings.telephony.identity.code_pending', { minutes })}</p>
      <Input
        id="telephony-identity-code"
        label={t('settings.telephony.identity.code_label')}
        inputMode="numeric"
        autoComplete="one-time-code"
        value={code}
        onChange={event => {
          setCode(event.target.value);
          setError(null);
        }}
        error={error ?? undefined}
        // Read-only, never disabled, while busy: the focused field keeps the keyboard.
        readOnly={busy}
      />
      <div className="flex flex-col gap-2 sm:flex-row">
        <Button
          type="submit"
          size="sm"
          disabled={!code.trim()}
          isLoading={confirming.isLoading}
          aria-disabled={confirming['aria-disabled']}
        >
          {t('settings.telephony.identity.confirm_code')}
        </Button>
        <Button type="button" size="sm" variant="ghost" {...press('again', onStart)}>
          {t('settings.telephony.identity.call_again')}
        </Button>
      </div>
    </form>
  );
}

function VerificationBadge({ lng, verified }: { lng: Language; verified: boolean }) {
  const { t } = useTranslation(lng);
  if (verified) {
    return (
      <Badge
        variant="success"
        size="sm"
        icon={<CheckCircle2 className="h-3 w-3" aria-hidden="true" />}
      >
        {t('settings.telephony.identity.verified')}
      </Badge>
    );
  }
  return (
    <Badge variant="warning" size="sm">
      {t('settings.telephony.identity.unverified')}
    </Badge>
  );
}

function UnverifiedSteps(props: VerificationPanelProps) {
  const { lng, identity, busy, onStart } = props;
  const { t } = useTranslation(lng);
  // The domain switches, the context switch and the call mode raise `busy` too: the call
  // button says it is on its way only once pressed.
  const call = usePressedButton<'verify'>(busy);
  const [startError, setStartError] = useState<Refusal>(null);

  const start = async (): Promise<Refusal> => {
    const refusal = await onStart();
    setStartError(refusal);
    return refusal;
  };

  return (
    <>
      <p className="text-xs text-muted-foreground">
        {t('settings.telephony.identity.verification_help')}
      </p>
      {!identity.verification_pending && (
        <LeavingButton
          type="button"
          size="sm"
          variant="outline"
          disabled={!identity.phone_number}
          {...call('verify', start)}
        >
          <PhoneCall className="mr-2 h-4 w-4" aria-hidden="true" />
          {t('settings.telephony.identity.verify_by_call')}
        </LeavingButton>
      )}
      {startError && (
        <p role="alert" className="text-sm text-destructive">
          {startError}
        </p>
      )}
      {identity.verification_pending && <CodeForm {...props} onStart={start} />}
    </>
  );
}

function VerificationPanel(props: VerificationPanelProps) {
  const { lng, identity } = props;
  const { t } = useTranslation(lng);
  return (
    <div className="rounded-lg border border-border bg-background [--lia-field-background:var(--color-card)] p-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">
          {t('settings.telephony.identity.verification_title')}
        </span>
        <VerificationBadge lng={lng} verified={identity.verified} />
      </div>
      {identity.verified ? (
        <VerifiedLine lng={lng} verifiedAt={identity.verified_at} />
      ) : (
        <UnverifiedSteps {...props} />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 3. The context switch
// ---------------------------------------------------------------------------

function RichContextSwitch({
  lng,
  identity,
  busy,
  onChange,
}: {
  lng: Language;
  identity: TelephonyIdentity;
  busy: boolean;
  onChange: (enabled: boolean) => Promise<Refusal>;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border bg-background p-3">
      <div className="flex-1">
        <p className="text-sm font-medium">{t('settings.telephony.identity.rich_context_label')}</p>
        <p className="text-xs text-muted-foreground">
          {t('settings.telephony.identity.rich_context_help')}
        </p>
      </div>
      <Switch
        checked={identity.rich_context_enabled}
        onCheckedChange={value => void onChange(value)}
        busy={busy}
        aria-label={t('settings.telephony.identity.rich_context_label')}
      />
    </div>
  );
}

// ---------------------------------------------------------------------------
// The domains the phone may read for this person (lot 8)
// ---------------------------------------------------------------------------

/**
 * Two domains wear a name of this screen's rather than the register's. What LIA
 * remembers reads as `context` there, and the person knows it as memory; `memory` is
 * offered a voice for the search of what was SAID, which the register's own label
 * (« long-term memory ») would confuse with the first.
 */
const DOMAIN_LABEL_KEYS: Readonly<Record<string, string>> = {
  context: 'settings.telephony.identity.domain_memory',
  memory: 'settings.telephony.identity.domain_exchanges',
};

function domainLabelKey(domain: string): string {
  return DOMAIN_LABEL_KEYS[domain] ?? `treatments.domains.${domain}`;
}

function DomainsPanel({
  lng,
  identity,
  busy,
  onChange,
}: {
  lng: Language;
  identity: TelephonyIdentity;
  busy: boolean;
  onChange: (domains: string[]) => Promise<Refusal>;
}) {
  const { t } = useTranslation(lng);
  const disabled = new Set(identity.disabled_domains);
  const listed = new Set(identity.available_domains);
  // A choice about a domain this instance does not serve today is kept as it is: the
  // server lists the domains a voice lookup reads HERE, and the person's record
  // outlives a family the deployment unmounted.
  const kept = identity.disabled_domains.filter(domain => !listed.has(domain));
  const toggle = (domain: string, on: boolean) => {
    const next = new Set(disabled);
    if (on) next.delete(domain);
    else next.add(domain);
    void onChange([...kept, ...identity.available_domains.filter(d => next.has(d))]);
  };
  const rows = identity.available_domains.map(domain => ({
    domain,
    label: t(domainLabelKey(domain)),
  }));
  rows.sort((a, b) => a.label.localeCompare(b.label, lng));

  return (
    <fieldset className="min-w-0 space-y-2 rounded-lg border bg-background p-3">
      <legend className="sr-only">{t('settings.telephony.identity.domains_title')}</legend>
      <h3 className="text-sm font-medium">{t('settings.telephony.identity.domains_title')}</h3>
      <p className="text-xs text-muted-foreground">
        {t('settings.telephony.identity.domains_help')}
      </p>
      <ul className="grid gap-2 sm:grid-cols-2">
        {rows.map(({ domain, label }) => (
          <li key={domain} className="flex items-center justify-between gap-3">
            <span className="text-sm">{label}</span>
            <Switch
              checked={!disabled.has(domain)}
              onCheckedChange={value => toggle(domain, value)}
              busy={busy}
              aria-label={label}
            />
          </li>
        ))}
      </ul>
    </fieldset>
  );
}

// ---------------------------------------------------------------------------
// The section
// ---------------------------------------------------------------------------

function IdentityPanels({
  lng,
  hook,
  offered,
}: {
  lng: Language;
  hook: UseTelephonyIdentityReturn;
  offered: boolean;
}) {
  const { identity, isLoading, isBusy } = hook;
  if (isLoading || !identity) return <LoadingSpinner size="sm" />;
  if (!offered) {
    return <StoredNumber lng={lng} identity={identity} busy={isBusy} onClear={hook.clearNumber} />;
  }
  return (
    <div className="space-y-4">
      <NumberPanel
        lng={lng}
        identity={identity}
        busy={isBusy}
        onSave={hook.setNumber}
        onClear={hook.clearNumber}
      />
      <VerificationPanel
        lng={lng}
        identity={identity}
        busy={isBusy}
        codeExpiresInSeconds={hook.codeExpiresInSeconds}
        onStart={hook.startVerification}
        onConfirm={hook.confirmCode}
      />
      <CallModeField
        lng={lng}
        id="telephony-identity-call-mode"
        identity={identity}
        busy={isBusy}
        onChange={hook.setCallMode}
      />
      {identity.call_mode_effective === 'direct' && (
        <RichContextSwitch
          lng={lng}
          identity={identity}
          busy={isBusy}
          onChange={hook.setRichContext}
        />
      )}
      <DomainsPanel
        lng={lng}
        identity={identity}
        busy={isBusy}
        onChange={hook.setDisabledDomains}
      />
    </div>
  );
}

export default function TelephonyIdentitySection({ lng }: BaseSettingsProps) {
  const { user } = useAuth();
  return <OwnedTelephonyIdentitySection key={user?.id ?? 'signed-out'} lng={lng} />;
}

function OwnedTelephonyIdentitySection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  // Declaring a number, verifying it by a call and tuning owner calls are the
  // capability; a number already stored is the person's record (ADR-280).
  const offered = capabilityAvailable(config, 'telephony');
  const hook = useTelephonyIdentity();

  if (hook.isUnavailable) return null;
  // Under the switch the section has one thing to show: a number to take back.
  if (!offered && hook.identity && !hook.identity.phone_number) return null;

  return (
    <SettingsSection
      value="telephony-identity"
      title={t('settings.telephony.identity.title')}
      description={t('settings.telephony.identity.description')}
      icon={Smartphone}
    >
      <IdentityPanels lng={lng} hook={hook} offered={offered} />
    </SettingsSection>
  );
}
