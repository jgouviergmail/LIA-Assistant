'use client';

/**
 * What the notice banner shows of one notice (ADR-406).
 *
 * A chat notice carries its own preview, plain text, bounded by the server. An SMS notice
 * carries no text: it is read through the SMS route, which holds the SMS read authority
 * and the sender's resolved name (the toast reads it the same way), and an unreadable one
 * still says an SMS arrived. A private subject shows a neutral line until the person
 * unfolds the banner — what a locked phone shows of the same push.
 */

import { useTranslation } from 'react-i18next';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type { Notice } from '@/types/notifications';
import type { SmsMessage } from '@/types/sms';

export interface NoticeContent {
  /** The SMS's sender; null for a chat notice. */
  title: string | null;
  /** The words shown. */
  text: string;
  /** The server kept only the beginning: « open » shows the whole message. */
  truncated: boolean;
}

/**
 * @param notice - The notice shown.
 * @param unfolded - Whether the person unfolded the banner (a private subject reads then).
 * @param smsOffered - Whether the instance offers the SMS (its route is mounted).
 * @returns The title, the words and whether more exists.
 */
export function useNoticeContent(
  notice: Notice,
  unfolded: boolean,
  smsOffered: boolean
): NoticeContent {
  const { t } = useTranslation();
  const smsId = notice.target.kind === 'sms' ? notice.target.message_id : null;
  const { data: sms } = useApplicationAccountQuery<SmsMessage>(
    `/sms/${encodeURIComponent(smsId ?? '')}`,
    'NoticeBanner',
    smsId !== null && smsOffered
  );

  if (smsId !== null) {
    // The answer of the SMS shown, never the one read for the notice shown before.
    return sms?.id === smsId
      ? { title: sms.display_name, text: sms.body, truncated: false }
      : { title: null, text: t('sms.new_received'), truncated: false };
  }
  if (notice.sensitive && !unfolded) {
    return { title: null, text: t('notices.sensitive'), truncated: false };
  }
  return { title: null, text: notice.preview ?? '', truncated: notice.preview_truncated };
}
