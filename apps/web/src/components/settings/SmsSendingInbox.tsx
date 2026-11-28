'use client';

/**
 * « Where your iPhone receives the commands » in Settings › SMS (spec 2026-11-18, § 5.2,
 * amended 2026-11-19): the mailbox's own address by default, or another the person proves
 * theirs — one their iPhone's Mail receives at once. LIA e-mails a code from the mailbox to that
 * address; typed back here, the address serves once the person confirms their Shortcut follows.
 *
 * The confirm stays inert until every digit is typed, so a typo never spends one of the few
 * attempts the server allows. A refusal is told beside the field it concerns (and once: the
 * fold's head leaves it here); when no field is shown any more — a code that expired — it is
 * told in the section. The focus follows the person's own acts, never a re-read.
 */
import { type RefObject, useId, useLayoutEffect, useRef, useState } from 'react';
import { Inbox } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { useAuth } from '@/hooks/useAuth';
import type { SmsSending } from '@/hooks/useSmsSending';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import type { SmsSendRefusal } from '@/lib/sms/sending';
import type { SmsSendingStatus } from '@/types/sms';

type FocusTarget = 'address' | 'code' | 'change';

export function SmsSendingInbox({
  status,
  sending,
  refusal,
  lng,
}: {
  status: SmsSendingStatus;
  sending: SmsSending;
  /** A refusal of choosing or proving the address (`isDestinationRefusal`), or none. */
  refusal: SmsSendRefusal | null;
  lng: Language;
}) {
  const { t } = useTranslation(lng, 'translation');
  const titleId = useId();
  const hintId = useId();
  const [editing, setEditing] = useState(false);
  const [address, setAddress] = useState('');
  const addressRef = useRef<HTMLInputElement>(null);
  const codeRef = useRef<HTMLInputElement>(null);
  const changeRef = useRef<HTMLButtonElement>(null);
  // Where the focus goes once the screen the person's act asked for is drawn.
  const focusNext = useRef<FocusTarget | null>(null);
  useLayoutEffect(() => {
    const next = focusNext.current;
    if (next === null) return;
    const target = { address: addressRef, code: codeRef, change: changeRef }[next].current;
    if (target) {
      target.focus();
      focusNext.current = null;
    }
  });

  const pending = status.destination_pending;
  const ready = status.connector === 'ready' && status.address !== null;
  const told = refusal ? t(refusal.key, refusal.values) : undefined;

  const request = async (typed: string) => {
    if (sending.busy || !typed.trim()) return;
    const next = await sending.requestDestination(typed.trim());
    // Refused: the field keeps what was typed, the refusal beside it.
    if (!next) return;
    setEditing(false);
    setAddress('');
    focusNext.current = next.destination_pending ? 'code' : 'change';
  };
  const callOff = async () => {
    if (sending.busy) return;
    if (await sending.cancelDestinationChange()) focusNext.current = 'change';
  };

  return (
    <section aria-labelledby={titleId} className="space-y-3 rounded-lg border bg-card p-3">
      <h3 id={titleId} className="flex items-center gap-2 text-sm font-medium">
        <Inbox className="h-4 w-4 text-primary" aria-hidden="true" />
        {t('sms.sending.inbox.title')}
      </h3>
      {status.destination && (
        <p className="break-words text-sm">
          {t(status.destination_custom ? 'sms.sending.inbox.custom' : 'sms.sending.inbox.own', {
            address: status.destination,
          })}
        </p>
      )}
      {pending ? (
        <DestinationProof
          status={status}
          pending={pending}
          sending={sending}
          told={told}
          codeRef={codeRef}
          onResend={() => void request(pending)}
          onCallOff={() => void callOff()}
          lng={lng}
        />
      ) : editing ? (
        <form
          noValidate
          className="space-y-2"
          onSubmit={event => {
            event.preventDefault();
            void request(address);
          }}
        >
          <Input
            ref={addressRef}
            type="email"
            inputMode="email"
            autoComplete="email"
            autoCapitalize="none"
            spellCheck={false}
            label={t('sms.sending.inbox.label')}
            value={address}
            error={told}
            aria-describedby={hintId}
            onChange={event => setAddress(event.target.value)}
          />
          <p id={hintId} className="text-xs text-muted-foreground">
            {t('sms.sending.inbox.hint')}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="submit"
              size="sm"
              isLoading={sending.busy}
              aria-disabled={!address.trim() || undefined}
            >
              {t('sms.sending.inbox.send_code')}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setEditing(false);
                setAddress('');
                focusNext.current = 'change';
              }}
            >
              {t('common.cancel')}
            </Button>
          </div>
        </form>
      ) : (
        <>
          {told && (
            <p role="alert" className="text-sm text-destructive">
              {told}
            </p>
          )}
          {ready && (
            <div className="flex flex-wrap gap-2">
              <Button
                ref={changeRef}
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setEditing(true);
                  focusNext.current = 'address';
                }}
              >
                {t('sms.sending.inbox.change')}
              </Button>
              {status.destination_custom && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  isLoading={sending.busy}
                  onClick={() => void sending.resetDestination()}
                >
                  {t('sms.sending.inbox.back')}
                </Button>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}

function DestinationProof({
  status,
  pending,
  sending,
  told,
  codeRef,
  onResend,
  onCallOff,
  lng,
}: {
  status: SmsSendingStatus;
  pending: string;
  sending: SmsSending;
  told: string | undefined;
  codeRef: RefObject<HTMLInputElement | null>;
  onResend: () => void;
  onCallOff: () => void;
  lng: Language;
}) {
  const { t } = useTranslation(lng, 'translation');
  const { user } = useAuth();
  const [code, setCode] = useState('');
  const digits = code.replace(/\s/g, '');
  const complete = /^\d+$/.test(digits) && digits.length === status.destination_code_length;
  const until = status.destination_pending_until
    ? new Intl.DateTimeFormat(lng, {
        timeZone: accountTimezone(user),
        timeStyle: 'short',
      }).format(new Date(status.destination_pending_until))
    : '';
  const verify = async () => {
    if (sending.busy || !complete) return;
    if (await sending.verifyDestination(digits)) setCode('');
  };
  return (
    <form
      noValidate
      className="space-y-2"
      onSubmit={event => {
        event.preventDefault();
        void verify();
      }}
    >
      <p className="break-words text-sm" aria-live="polite">
        {t('sms.sending.inbox.pending', { address: pending, time: until })}
      </p>
      <Input
        ref={codeRef}
        inputMode="numeric"
        autoComplete="one-time-code"
        label={t('sms.sending.inbox.code_label')}
        value={code}
        error={told}
        onChange={event => setCode(event.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="sm"
          isLoading={sending.busy}
          aria-disabled={!complete || undefined}
        >
          {t('sms.sending.inbox.confirm')}
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={onResend}>
          {t('sms.sending.inbox.resend')}
        </Button>
        <Button type="button" variant="outline" size="sm" onClick={onCallOff}>
          {t('sms.sending.inbox.call_off')}
        </Button>
      </div>
    </form>
  );
}
