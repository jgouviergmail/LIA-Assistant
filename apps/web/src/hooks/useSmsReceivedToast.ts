'use client';
import { createElement, useCallback, useEffect, useRef } from 'react';
import { MessageSquareText } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { ToastActions } from '@/components/ui/toast-actions';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { useLocalizedRouter } from '@/hooks/useLocalizedRouter';
import apiClient from '@/lib/api-client';
import { publishApplicationResources } from '@/lib/application-resources';
import { logger } from '@/lib/logger';
import { smsAvailable } from '@/lib/sms/availability';
import { eraseOneSms } from '@/lib/sms/erase';
import type { SmsReceivedSignal } from '@/lib/sms/notification';
import type { SmsMessage } from '@/types/sms';

/** How long a notice waits for its message before announcing the arrival alone. */
export const SMS_NOTICE_READ_TIMEOUT_MS = 4000;
/** A notice that shows the message stays long enough to read it. */
export const SMS_NOTICE_DURATION_MS = 8000;

interface NoticeScope {
  ids: Set<string>;
  signal: AbortSignal;
}

/** The announced message through the session-only archive read, or null when unreadable. */
async function readNoticeMessage(
  messageId: string,
  signal: AbortSignal
): Promise<SmsMessage | null> {
  try {
    return await apiClient.get<SmsMessage>(`/sms/${encodeURIComponent(messageId)}`, {
      signal,
      timeout: SMS_NOTICE_READ_TIMEOUT_MS,
    });
  } catch (error) {
    // Erased meanwhile, archive closed, network: the arrival is still announced.
    logger.debug('sms_notice_read_failed', {
      component: 'useSmsReceivedToast',
      errorType: error instanceof Error ? error.name : typeof error,
    });
    return null;
  }
}

/**
 * The received-SMS notice: its sender as the bold title, its text below.
 *
 * The signal carries no sender and no body (ADR-357 keeps the wire
 * content-free); both are read through the session-only archive read when the
 * signal arrives, and a failed read still announces a new SMS. An account
 * change or an unmount aborts the read and dismisses what was shown, and a
 * stale account callback can neither show nor navigate. A notice that shows its message
 * offers Open, Reply and Delete (Task 12) on ONE row under its text, the three at one
 * height and centred in the notice (`ToastActions`); a notice announcing the arrival alone
 * offers Open there. Delete erases that one message through the page's own two steps
 * (`eraseOneSms`) and says how it ended.
 */
export function useSmsReceivedToast(ownerId: string | undefined) {
  const { t } = useTranslation();
  const router = useLocalizedRouter();
  const { isCurrent, lifetime } = useApplicationAccountLifetime(ownerId);
  const { config } = useAppConfig();
  // SMS switched off: a late signal shows nothing and reads nothing (a closed route).
  const offered = smsAvailable(config);
  const notices = useRef<NoticeScope | null>(null);
  useEffect(() => {
    const ids = new Set<string>();
    const controller = new AbortController();
    notices.current = { ids, signal: controller.signal };
    return () => {
      controller.abort();
      for (const id of ids) toast.dismiss(id);
      ids.clear();
    };
  }, [lifetime]);
  return useCallback(
    (signal: SmsReceivedSignal) => {
      const scope = notices.current;
      if (!scope || !offered || !isCurrent() || signal.user_id !== ownerId) return;
      // The person switched the SMS toast off (ADR-406): the lists still follow, no toast.
      if (signal.toast === false) return;
      const id = `sms:${signal.occurrence_id}`;
      scope.ids.add(id);
      const opened = `/dashboard/sms?message=${encodeURIComponent(signal.message_id)}`;
      let deleting = false;
      // The row is the notice's own, so Sonner closes nothing: an action that leaves dismisses.
      const open = () => {
        if (!isCurrent()) return;
        toast.dismiss(id);
        router.push(opened);
      };
      const reply = () => {
        if (!isCurrent()) return;
        toast.dismiss(id);
        router.push(`${opened}&reply=1`);
      };
      const erase = async () => {
        if (deleting || !isCurrent()) return;
        deleting = true;
        const outcome = await eraseOneSms(
          (endpoint, body) => apiClient.post(endpoint, body),
          signal.message_id,
          { stillCurrent: isCurrent }
        );
        deleting = false;
        if (!isCurrent() || outcome === 'abandoned') return;
        if (ownerId) publishApplicationResources(ownerId, new Set(['sms']));
        if (outcome === 'erased') {
          toast.dismiss(id);
          toast.success(t('sms.notice.deleted'));
        } else {
          toast.error(t(outcome === 'uncertain' ? 'sms.unknown_result' : 'sms.notice.not_deleted'));
        }
      };
      void readNoticeMessage(signal.message_id, scope.signal).then(message => {
        if (scope.signal.aborted || !scope.ids.has(id) || !isCurrent()) return;
        toast.info(message ? message.display_name : t('sms.new_received'), {
          id,
          icon: createElement(MessageSquareText, { 'aria-hidden': true }),
          // The SMS is plain text: rendered as children, never as Markdown.
          description: message
            ? createElement(
                'span',
                { dir: 'auto', className: 'block line-clamp-4 whitespace-pre-line' },
                message.body
              )
            : undefined,
          duration: message ? SMS_NOTICE_DURATION_MS : undefined,
          onAutoClose: () => {
            scope.ids.delete(id);
          },
          onDismiss: () => {
            scope.ids.delete(id);
          },
          // One row, one size: the three share a height and stand centred in the notice.
          action: createElement(
            ToastActions,
            null,
            createElement(Button, { type: 'button', onClick: open }, t('sms.notice.open')),
            ...(message
              ? [
                  createElement(
                    Button,
                    { type: 'button', variant: 'outline', onClick: reply },
                    t('sms.notice.reply')
                  ),
                  createElement(
                    Button,
                    {
                      type: 'button',
                      variant: 'outline',
                      className: 'text-destructive',
                      onClick: () => void erase(),
                    },
                    t('sms.notice.delete')
                  ),
                ]
              : [])
          ),
        });
      });
    },
    [isCurrent, offered, ownerId, t, router]
  );
}
