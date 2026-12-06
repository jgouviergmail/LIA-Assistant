'use client';

/**
 * Writing an SMS with LIA (spec 2026-11-18, § 5.9; ADR-372): the Tools' writing lines, at the end
 * of the message field's label.
 *
 * An answer to a received SMS offers « Suggest a reply »: the assistant's own writer, reading the
 * thread with the person's SMS assistant consent (ADR-357). Without that consent the line says why
 * and links to the setting, and nothing is asked. Words already written can be changed or
 * translated, as in every composer of the Tools. A proposal changes nothing until the person
 * chooses it, and only their click sends. Offered while the assists are on and publish their
 * bounds, never otherwise.
 */
import Link from 'next/link';

import { MessageSquareReply } from '@/lib/icons';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { settingsSectionHref } from '@/lib/settings-sections';
import { smsAvailable } from '@/lib/sms/availability';
import { ASSIST_PATHS } from '@/lib/workbench/assist';
import { toolAssistsAvailable } from '@/lib/workbench/availability';
import { useWritingAssistBounds } from '@/components/selection-assist/useWritingAssistBounds';
import type { Say } from '@/components/workbench/assist/lines';
import { rewriteLines, translateLine } from '@/components/workbench/assist/writingLines';
import { WritingAssist, type WritingLine } from '@/components/workbench/assist/WritingAssist';
import type { SmsSendingStatus } from '@/types/sms';

export interface SmsComposerAssistProps {
  lng: Language;
  status: SmsSendingStatus;
  /** The received SMS answered, when the field writes an answer. */
  inReplyTo?: string;
  /** What the field holds. */
  text: string;
  /** What the field holds once the person chose LIA's words. */
  onText: (text: string) => void;
}

/** Why « Suggest a reply » cannot read the thread, and where the person allows it. */
function ConsentNote({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <p>
      {t('sms.assist.consent')}{' '}
      <Link
        href={settingsSectionHref(lng, 'sms')}
        className="font-medium text-primary underline-offset-4 hover:underline"
      >
        {t('sms.assist.consent_link')}
      </Link>
    </p>
  );
}

function replyLine(lng: Language, messageId: string, reads: boolean, t: Say): WritingLine {
  return {
    key: 'reply',
    label: t('sms.assist.reply'),
    icon: MessageSquareReply,
    path: ASSIST_PATHS.smsReply,
    body: instruction => ({ message_id: messageId, instruction }),
    instruction: 'optional',
    suggestions: [
      t('workbench.assist.writing.accept'),
      t('workbench.assist.writing.decline'),
      t('workbench.assist.writing.delay'),
    ],
    blocked: reads ? undefined : <ConsentNote lng={lng} />,
  };
}

/** @returns The field's words with LIA's after them, or LIA's alone. */
function joined(text: string, words: string, separator: string): string {
  const own = text.trimEnd();
  return own ? `${own}${separator}${words}` : words;
}

export function SmsComposerAssist({
  lng,
  status,
  inReplyTo,
  text,
  onText,
}: SmsComposerAssistProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const bounds = useWritingAssistBounds();
  if (!bounds || !toolAssistsAvailable(config) || !smsAvailable(config)) return null;
  const own = text.trim();
  const readable = own !== '' && own.length <= bounds.textMax;
  const lines: WritingLine[] = [
    ...(inReplyTo ? [replyLine(lng, inReplyTo, status.assistant_reads, t)] : []),
    ...(readable ? rewriteLines(t, own) : []),
    ...(readable ? [translateLine(t, lng, own)] : []),
  ];
  return (
    <WritingAssist
      lng={lng}
      compact
      lines={lines}
      blank={!own}
      maxInstruction={bounds.instructionMax}
      onApply={(answer, use) =>
        onText(use === 'add' ? joined(text, answer.text, '\n') : answer.text)
      }
      onDictated={bounds.dictates ? words => onText(joined(text, words, ' ')) : undefined}
    />
  );
}
