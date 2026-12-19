'use client';

/**
 * The answer field under a thread or a received SMS (spec 2026-11-18, § 5.7).
 *
 * An answer goes to the line that texted: a sender that reads as a number is answered on it
 * (the server reads it as a line and refuses one that cannot be texted back). A sender that is
 * a name is answered on a mobile line: the thread's own line when it has one, else the ONE line
 * the person's contacts give that name, already chosen (owner 2026-12-14: the contact of an
 * answer stands validated), else the contacts searched by that name for the person to choose.
 * A thread that only holds sent SMS writes to its line. Once an answer leaves, what became of
 * it is said by a notice — « handed to your iPhone », never « sent » — and the surface that
 * opened the field closes it. While sending is not set up, the field is a link to its
 * settings; while the instance does not offer it, nothing stands here.
 */
import type { TFunction } from 'i18next';
import Link from 'next/link';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useSmsSoleRecipient } from '@/hooks/useSmsSoleRecipient';
import { settingsSectionHref } from '@/lib/settings-sections';
import { smsSendingAvailable } from '@/lib/sms/availability';
import { readsAsNumber, smsStateKey } from '@/lib/sms/sending';
import { SmsComposer } from './SmsComposer';
import { useSmsSendingStatus } from './SmsSendingContext';
import type { Language } from '@/i18n/settings';
import type { SmsLine, SmsSendResult, SmsSendingStatus } from '@/types/sms';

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

/** What became of an answer that left, said once by a notice in the state's own words. */
function announce(result: SmsSendResult, t: TFunction): void {
  for (const item of result.outcomes) {
    const words = t(smsStateKey({ direction: 'out', state: item.state }) ?? 'sms.state.sending');
    if (item.state === 'emailed') toast.success(words);
    else if (item.state === 'failed') toast.error(words);
    else if (item.state === 'unknown') toast.warning(words);
    else toast.message(words);
  }
}

interface Ending {
  onSent: (result: SmsSendResult) => void;
  onCancel?: () => void;
}

/** An answer to a sender that is a name: its line, chosen when the contacts give only one. */
function ReplyToNamed({
  lng,
  status,
  received,
  name,
  sentLine,
  ending,
}: {
  lng: Language;
  status: SmsSendingStatus;
  received: SmsLine;
  name: string;
  sentLine?: string;
  ending: Ending;
}) {
  const { t } = useTranslation();
  const lookup = !sentLine && name.trim().length >= status.recipient_query_min_chars;
  const { settled, sole } = useSmsSoleRecipient(name, lookup);
  if (!settled) return <Skeleton className="h-32 w-full" label={t('common.loading')} />;
  const chosen = sentLine ? [{ line: sentLine, name }] : sole ? [sole] : [];
  return (
    <SmsComposer
      lng={lng}
      status={status}
      inReplyTo={received.id}
      single
      initialRecipients={chosen}
      initialQuery={chosen.length > 0 ? undefined : name}
      {...ending}
    />
  );
}

export function SmsReply({ lng, name, received, sentLine, onSent, onCancel }: SmsReplyProps) {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  const status = useSmsSendingStatus();
  // How the field ends, whichever line it answers on: what became of the answer is said, then
  // the surface that opened the field closes it.
  const ending: Ending = {
    onSent: result => {
      announce(result, t);
      onSent?.(result);
    },
    onCancel,
  };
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
      <ReplyToNamed
        lng={lng}
        status={status}
        received={received}
        name={name}
        sentLine={sentLine}
        ending={ending}
      />
    );
  if (sentLine)
    return (
      <SmsComposer lng={lng} status={status} recipient={{ line: sentLine, name }} {...ending} />
    );
  return null;
}
