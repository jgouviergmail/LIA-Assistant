'use client';

/**
 * What a sent SMS offers, by where its hand-off stands (spec 2026-11-18, § 5.4, § 5.7).
 *
 * A hand-off that certainly never left is handed over again (« Retry », the same message); one
 * that may have left is never sent twice by itself — « Send again » is a NEW submission the
 * person makes, of the same text to the same number. A refusal is said where it happened.
 * Both are acts: offered only while sending is offered and on (the page's sending status),
 * never as a button whose only answer is a refusal — the sent message itself stays (ADR-280).
 */
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Repeat, RotateCcw } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useSmsSend } from '@/hooks/useSmsSend';
import {
  smsMayHaveLeft,
  smsRetryable,
  smsSendRefusal,
  type SmsSendRefusal,
} from '@/lib/sms/sending';
import { smsSendingAvailable } from '@/lib/sms/availability';
import { generateUUID } from '@/lib/utils';
import { useSmsSendingStatus } from './SmsSendingContext';
import type { SmsLine } from '@/types/sms';

export function SmsSentActions({ message }: { message: SmsLine }) {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  const status = useSmsSendingStatus();
  const { send, retry, sending } = useSmsSend();
  const [refusal, setRefusal] = useState<SmsSendRefusal | null>(null);
  const retryable = smsRetryable(message);
  const mayHaveLeft = smsMayHaveLeft(message);
  if (!smsSendingAvailable(config) || !status?.offered || !status.enabled) return null;
  if (!retryable && !mayHaveLeft) return null;
  const act = async () => {
    if (sending) return;
    setRefusal(null);
    try {
      if (retryable) await retry(message.id);
      else
        await send({
          recipients: [message.sender],
          body: message.body,
          idempotency_key: generateUUID(),
        });
    } catch (error) {
      setRefusal(smsSendRefusal(error));
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      {mayHaveLeft && (
        <p className="text-xs text-muted-foreground">{t('sms.state.unknown_hint')}</p>
      )}
      <Button
        type="button"
        variant="outline"
        size="sm"
        isLoading={sending}
        onClick={() => void act()}
      >
        {retryable ? (
          <RotateCcw className="h-4 w-4" aria-hidden="true" />
        ) : (
          <Repeat className="h-4 w-4" aria-hidden="true" />
        )}
        {t(retryable ? 'sms.state.retry' : 'sms.state.send_again')}
      </Button>
      {refusal && (
        <p role="alert" className="w-full text-xs text-destructive">
          {t(refusal.key, refusal.values)}
        </p>
      )}
    </div>
  );
}
