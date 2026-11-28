'use client';

/**
 * The answer field under a thread or a received SMS (spec 2026-11-18, § 5.7).
 *
 * An answer goes to the line that texted: a sender that reads as a number is answered on it
 * (the server reads it as a line and refuses one that cannot be texted back). A sender that is
 * a name is answered on a mobile line the person chooses — the thread's own line when it has
 * one, else the person's contacts searched by that name. A thread that only holds sent SMS
 * writes to its line. While sending is not set up, the field is a link to its settings; while
 * the instance does not offer it, nothing stands here.
 */
import Link from 'next/link';
import { useTranslation } from 'react-i18next';
import { useAppConfig } from '@/hooks/useAppConfig';
import { settingsSectionHref } from '@/lib/settings-sections';
import { smsSendingAvailable } from '@/lib/sms/availability';
import { readsAsNumber } from '@/lib/sms/sending';
import { SmsComposer } from './SmsComposer';
import { useSmsSendingStatus } from './SmsSendingContext';
import type { Language } from '@/i18n/settings';
import type { SmsLine, SmsSendResult } from '@/types/sms';

export interface SmsReplyProps {
  lng: Language;
  /** Who the answer goes to, as the page names them. */
  name: string;
  /** The received SMS being answered, when there is one. */
  received?: SmsLine;
  /** The thread's own line, from an SMS sent to it. */
  sentLine?: string;
  /** The answer was handed over: a surface that opened the field may close it. */
  onSent?: (result: SmsSendResult) => void;
  /** « Cancel », where a surface that opened the field closes it without sending. */
  onCancel?: () => void;
}

export function SmsReply({ lng, name, received, sentLine, onSent, onCancel }: SmsReplyProps) {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  const status = useSmsSendingStatus();
  // How the field ends, whichever line it answers on.
  const ending = { onSent, onCancel };
  if (!smsSendingAvailable(config) || !status?.offered) return null;
  if (!status.enabled)
    return (
      <p className="text-sm text-muted-foreground">
        <Link
          href={settingsSectionHref(lng, 'sms')}
          className="font-medium text-primary underline-offset-4 hover:underline"
        >
          {t('sms.send.setup_link')}
        </Link>
      </p>
    );
  if (received && readsAsNumber(received.sender))
    return (
      <SmsComposer
        lng={lng}
        status={status}
        inReplyTo={received.id}
        recipient={{ line: received.sender, name }}
        {...ending}
      />
    );
  if (received)
    return (
      <SmsComposer
        lng={lng}
        status={status}
        inReplyTo={received.id}
        single
        initialRecipients={sentLine ? [{ line: sentLine, name }] : []}
        initialQuery={sentLine ? undefined : name}
        {...ending}
      />
    );
  if (sentLine)
    return (
      <SmsComposer lng={lng} status={status} recipient={{ line: sentLine, name }} {...ending} />
    );
  return null;
}
