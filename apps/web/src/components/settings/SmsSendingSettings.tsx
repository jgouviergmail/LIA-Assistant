'use client';

/**
 * « Sending SMS » in Settings › SMS (spec 2026-11-18, § 5.2, § 5.7): what happens, in four
 * steps; whether the mailbox can carry it; where the iPhone receives the commands (its own
 * address, or another the person proves theirs — `SmsSendingInbox`); the person's explicit
 * switch; the code their iPhone's Shortcut checks (masked, shown, copied, regenerated behind a
 * confirmation); the Shortcut itself, step by step, with the exact values to copy; how fast the
 * mailbox reaches the iPhone, when LIA knows it; a test; the day's counts.
 *
 * Nothing here says an SMS was sent: LIA hands an e-mail to the iPhone, and the iPhone sends.
 * The code is read only when asked for, never cached, and never shown to a model.
 */
import { useId, useState } from 'react';
import { toast } from 'sonner';
import { Copy, Eye, EyeOff, KeyRound, RotateCcw, Send, Smartphone } from '@/lib/icons';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { useAppConfig } from '@/hooks/useAppConfig';
import { type SmsSending, useSmsSending } from '@/hooks/useSmsSending';
import { useTelephonyIdentity } from '@/hooks/useTelephonyIdentity';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { capabilityAvailable } from '@/lib/capability-availability';
import { smsSendingAvailable } from '@/lib/sms/availability';
import { isDestinationRefusal, smsSendRefusal, smsStateKey } from '@/lib/sms/sending';
import type { SmsSendResult, SmsSendingStatus } from '@/types/sms';
import { SmsSendingInbox } from './SmsSendingInbox';

const STEPS = ['write', 'mail', 'shortcut', 'handed'] as const;
const SHORTCUT_STEPS = ['automation', 'check', 'split', 'send'] as const;

export function SmsSendingSettings({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng, 'translation');
  const { config } = useAppConfig();
  // Switched off by the operator: nothing of sending is read or offered (ADR-280).
  const sending = useSmsSending(smsSendingAvailable(config));
  const status = sending.status.data;
  if (status)
    return status.offered ? <SendingFold status={status} sending={sending} lng={lng} /> : null;
  // A status that cannot be read is said: read as « not offered », the fold would vanish.
  return sending.status.error ? (
    <p role="alert" className="text-sm text-destructive">
      {t('sms.sending.unavailable')}
    </p>
  ) : null;
}

interface FoldProps {
  status: SmsSendingStatus;
  sending: SmsSending;
  lng: Language;
}

/**
 * The switch is a line of the page, under the push's and shaped like it (owner, 2026-11-19);
 * what it refuses and a paused route are said beside it. The fold holds the rest: how it works,
 * the mailbox, the address, the code, the Shortcut, the test. It opens by itself on what comes
 * next once sending is on, and on an address that is not the mailbox's own — a fold never hides
 * a value the person chose.
 */
function SendingFold({ status, sending, lng }: FoldProps) {
  const { t } = useTranslation(lng, 'translation');
  const [open, setOpen] = useState(
    () => status.destination_custom || status.destination_pending !== null
  );
  const refusal = sending.failure ? smsSendRefusal(sending.failure) : null;
  // A refusal about the address the iPhone receives is told beside its field, not here.
  const inboxRefusal = refusal && isDestinationRefusal(refusal) ? refusal : null;
  const headRefusal = inboxRefusal ? null : refusal;
  const turnOn = async () => {
    if (await sending.activate()) setOpen(true);
  };
  return (
    <>
      <SendingSwitch
        status={status}
        busy={sending.busy}
        lng={lng}
        onTurn={on => void (on ? turnOn() : sending.deactivate())}
      />
      {headRefusal && (
        <p role="alert" className="pb-4 text-sm text-destructive">
          {t(headRefusal.key, headRefusal.values)}
        </p>
      )}
      {status.enabled && status.destination_changed && (
        <RouteChanged status={status} sending={sending} lng={lng} />
      )}
      <Disclosure
        icon={Send}
        title={t('sms.sending.title')}
        surface="nested"
        open={open}
        onOpenChange={setOpen}
      >
        <div className="min-w-0 space-y-4 pt-2" aria-busy={sending.busy || undefined}>
          <p className="text-sm">{t('sms.sending.intro')}</p>
          <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
            {STEPS.map(step => (
              <li key={step}>{t(`sms.sending.steps.${step}`)}</li>
            ))}
          </ol>
          <MailboxLine status={status} lng={lng} />
          <SmsSendingInbox status={status} sending={sending} refusal={inboxRefusal} lng={lng} />
          {status.has_code && <SendingCode lng={lng} sending={sending} />}
          {status.enabled && <WhileOn status={status} sending={sending} lng={lng} />}
          <p className="text-xs text-muted-foreground">{t('sms.sending.security')}</p>
        </div>
      </Disclosure>
    </>
  );
}

/** The page's sending line: the same shape as the push's, right under it. */
function SendingSwitch({
  status,
  busy,
  lng,
  onTurn,
}: {
  status: SmsSendingStatus;
  busy: boolean;
  lng: Language;
  onTurn: (on: boolean) => void;
}) {
  const { t } = useTranslation(lng, 'translation');
  const switchId = useId();
  return (
    <div className="flex items-center justify-between gap-4 pb-4">
      <div className="min-w-0 space-y-0.5">
        <Label htmlFor={switchId} className="text-sm font-medium">
          {t('sms.sending.switch')}
        </Label>
        <p id={`${switchId}-hint`} className="text-xs text-muted-foreground">
          {t('sms.sending.switch_hint')}
        </p>
      </div>
      <Switch
        id={switchId}
        aria-describedby={`${switchId}-hint`}
        checked={status.enabled}
        busy={busy}
        onCheckedChange={onTurn}
      />
    </div>
  );
}

/** Where commands come from or go changed: sending waits for the person's word. */
function RouteChanged({ status, sending, lng }: FoldProps) {
  const { t } = useTranslation(lng, 'translation');
  return (
    <div role="alert" className="mb-4 space-y-2 rounded-lg border border-destructive p-3">
      <p className="text-sm">
        {t('sms.sending.destination_changed', {
          sender: status.address ?? '',
          destination: status.destination ?? '',
        })}
      </p>
      <Button type="button" onClick={() => void sending.confirmDestination()}>
        {t('sms.sending.destination_confirm')}
      </Button>
    </div>
  );
}

/** What sending turned on offers: the Shortcut and a test (both need a ready mailbox), the day. */
function WhileOn({ status, sending, lng }: FoldProps) {
  const { t } = useTranslation(lng, 'translation');
  const ready = status.connector === 'ready' && status.address !== null;
  return (
    <>
      {ready && <ShortcutGuide status={status} code={sending.code} lng={lng} />}
      {ready && <SendingTest lng={lng} sending={sending} />}
      <p className="text-sm text-muted-foreground">
        {t('sms.sending.counts', {
          count: status.sent_today,
          failed: status.failed_today,
          uncertain: status.uncertain_today,
        })}
      </p>
    </>
  );
}

function MailboxLine({ status, lng }: { status: SmsSendingStatus; lng: Language }) {
  const { t } = useTranslation(lng, 'translation');
  return (
    <div className="space-y-1 text-sm">
      {status.connector === 'ready' ? (
        <p>
          {/* A mailbox nobody named is not given a name. */}
          {status.provider
            ? t('sms.sending.connector_ready', {
                address: status.address ?? '',
                provider: t(`sms.sending.providers.${status.provider}`),
              })
            : t('sms.sending.connector_ready_unnamed', { address: status.address ?? '' })}
        </p>
      ) : (
        <p className="text-destructive">{t(`sms.sending.connector_${status.connector}`)}</p>
      )}
      {status.region === null && (
        <p className="text-xs text-muted-foreground">{t('sms.sending.no_region')}</p>
      )}
    </div>
  );
}

function SendingCode({ lng, sending }: { lng: Language; sending: SmsSending }) {
  const { t } = useTranslation(lng, 'translation');
  const [confirming, setConfirming] = useState(false);
  const shown = sending.code;
  const copy = async () => {
    const code = shown ?? (await sending.revealCode());
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      toast.success(t('sms.sending.code_copied'));
    } catch {
      toast.error(t('sms.sending.code_copy_failed'));
    }
  };
  return (
    <div className="space-y-2 rounded-lg border bg-card p-3">
      <p className="flex items-center gap-2 text-sm font-medium">
        <KeyRound className="h-4 w-4 text-primary" aria-hidden="true" />
        {t('sms.sending.code_label')}
      </p>
      <p className="break-all font-mono text-sm" aria-live="polite">
        {shown ?? t('sms.sending.code_masked')}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => (shown ? sending.hideCode() : void sending.revealCode())}
        >
          {shown ? (
            <EyeOff className="h-4 w-4" aria-hidden="true" />
          ) : (
            <Eye className="h-4 w-4" aria-hidden="true" />
          )}
          {t(shown ? 'sms.sending.code_hide' : 'sms.sending.code_show')}
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={() => void copy()}>
          <Copy className="h-4 w-4" aria-hidden="true" />
          {t('sms.sending.code_copy')}
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={() => setConfirming(true)}>
          <RotateCcw className="h-4 w-4" aria-hidden="true" />
          {t('sms.sending.code_regenerate')}
        </Button>
      </div>
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('sms.sending.regenerate_title')}</AlertDialogTitle>
            <AlertDialogDescription>{t('sms.sending.regenerate_body')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={() => void sending.regenerateCode()}>
              {t('sms.sending.regenerate_confirm')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function ShortcutGuide({
  status,
  code,
  lng,
}: {
  status: SmsSendingStatus;
  code: string | null;
  lng: Language;
}) {
  const { t } = useTranslation(lng, 'translation');
  const values = {
    sender: status.address ?? '',
    destination: status.destination ?? status.address ?? '',
    code: code ?? t('sms.sending.code_placeholder'),
  };
  // The delay is the mailbox's the iPhone receives: LIA knows it for the sender's own only.
  const latency = status.destination_custom ? null : status.provider;
  return (
    <Disclosure icon={Smartphone} title={t('sms.sending.shortcut_title')} surface="nested">
      <div className="space-y-3 pt-2 text-sm">
        <ol className="list-decimal space-y-2 pl-5">
          {SHORTCUT_STEPS.map(step => (
            <li key={step}>{t(`sms.sending.shortcut.${step}`, values)}</li>
          ))}
        </ol>
        {latency && <p className="text-muted-foreground">{t(`sms.sending.latency.${latency}`)}</p>}
      </div>
    </Disclosure>
  );
}

function SendingTest({ lng, sending }: { lng: Language; sending: SmsSending }) {
  const { t } = useTranslation(lng, 'translation');
  const { config } = useAppConfig();
  // The verified number prefills the test only where telephony is offered: its route is closed
  // otherwise, and nothing is asked of it.
  const identity = useTelephonyIdentity(capabilityAvailable(config, 'telephony'));
  const verified = identity.identity?.verified ? (identity.identity.phone_number ?? '') : '';
  const [typed, setTyped] = useState<string | null>(null);
  const [result, setResult] = useState<SmsSendResult | null>(null);
  const number = typed ?? verified;
  const test = async () => {
    if (sending.busy || !number.trim()) return;
    setResult((await sending.sendTest(number.trim())) ?? null);
  };
  return (
    <div className="space-y-2">
      <Input
        label={t('sms.sending.test_label')}
        value={number}
        inputMode="tel"
        autoComplete="tel"
        onChange={event => setTyped(event.target.value)}
      />
      <Button
        type="button"
        variant="outline"
        isLoading={sending.busy}
        aria-disabled={!number.trim() || undefined}
        onClick={() => void test()}
      >
        <Send className="h-4 w-4" aria-hidden="true" />
        {t('sms.sending.test_action')}
      </Button>
      {result?.outcomes.map(outcome => (
        <p key={outcome.message_id} role="status" className="text-sm">
          {outcome.line} · {t(smsStateKey({ direction: 'out', state: outcome.state }) ?? '')}
        </p>
      ))}
    </div>
  );
}
