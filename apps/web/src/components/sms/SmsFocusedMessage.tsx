'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import { Reply } from '@/lib/icons';
import { accountTimezone } from '@/lib/account-timezone';
import { smsAvailable, smsSendingAvailable } from '@/lib/sms/availability';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { SmsMessageCard } from './SmsMessageList';
import { SmsReply } from './SmsReply';
import { useSmsSendingStatus } from './SmsSendingContext';
import type { SmsMessage, SmsSendResult } from '@/types/sms';
import type { Language } from '@/i18n/settings';

/**
 * The message a notification, a card or a link named, shown first. Under a received SMS,
 * « Reply » opens the answer field (a link's `?reply=1` opens it at once); once the answer is
 * handed over the field closes, what became of it is said by the answer's own notice
 * (`SmsReply`), and the page lets the message go (`onAnswered`: back to its normal display,
 * owner 2026-12-14). « Cancel » closes it without sending, the focus back on « Reply ». A
 * refusal keeps the field open, its words intact.
 */
export function SmsFocusedMessage({
  messageId,
  lng,
  reply = false,
  onReplyClosed,
  onAnswered,
}: {
  messageId: string;
  lng: Language;
  /** A link's `?reply=1`: the answer field opens with the message. */
  reply?: boolean;
  /** The answer field closed, handed over or cancelled: the surface that carried `?reply=1` lets it go. */
  onReplyClosed?: () => void;
  /** The answer was handed over: the page lets the message go and returns to its normal display. */
  onAnswered?: (result: SmsSendResult) => void;
}) {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  // SMS switched off: nothing is read, nothing is shown (a closed route answers a refusal only).
  const offered = smsAvailable(config);
  const sending = useSmsSendingStatus();
  const [replying, setReplying] = useState(reply);
  const reopen = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);
  const handedOver = (result: SmsSendResult) => {
    // Kept on screen by a page that does not let it go: the focus lands on « Reply ».
    returnFocus.current = true;
    setReplying(false);
    onReplyClosed?.();
    onAnswered?.(result);
  };
  const cancelled = () => {
    returnFocus.current = true;
    setReplying(false);
    onReplyClosed?.();
  };
  const answerAgain = () => setReplying(true);
  // « Cancel » went with the field it closed: the focus lands on the « Reply » that reopens it.
  useEffect(() => {
    if (replying || !returnFocus.current) return;
    returnFocus.current = false;
    reopen.current?.focus();
  }, [replying]);
  const { user } = useAuth();
  const { data, error, refetch } = useApplicationAccountQuery<SmsMessage>(
    `/sms/${encodeURIComponent(messageId)}`,
    'SmsFocusedMessage',
    offered
  );
  // Re-read in place: the message stays on screen until the answer lands.
  const refresh = useCallback(async () => {
    await refetch();
  }, [refetch]);
  useApplicationResourceSync(user?.id, 'sms', refresh);
  const focus = useRef<HTMLDivElement>(null);
  const focused = useRef(false);
  const initialFocus = useRef<Element | null>(null);
  useEffect(() => {
    initialFocus.current = document.activeElement;
  }, []);
  useEffect(() => {
    if (data && !focused.current) {
      focused.current = true;
      if (
        document.activeElement === document.body ||
        document.activeElement === initialFocus.current
      )
        focus.current?.focus();
    }
  }, [data]);
  if (!offered) return null;
  if (error)
    return (
      <p role="alert" className="text-sm text-destructive">
        {t('sms.unavailable')}
      </p>
    );
  return (
    <div
      ref={focus}
      tabIndex={-1}
      className="rounded-lg border border-primary/30 bg-background outline-offset-4"
      aria-label={t('sms.title')}
    >
      {data ? (
        <>
          <SmsMessageCard
            message={data}
            lng={lng}
            timezone={accountTimezone(user)}
            replyDoor={false}
          />
          {data.direction === 'in' && smsSendingAvailable(config) && sending?.offered && (
            <div className="space-y-3 px-4 pb-4 sm:px-5 sm:pb-5">
              {replying ? (
                <SmsReply
                  lng={lng}
                  name={data.display_name}
                  received={data}
                  onSent={handedOver}
                  onCancel={cancelled}
                />
              ) : (
                <Button
                  ref={reopen}
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={answerAgain}
                >
                  <Reply className="h-4 w-4" aria-hidden="true" />
                  {t('sms.send.reply_open')}
                </Button>
              )}
            </div>
          )}
        </>
      ) : (
        <Skeleton className="m-4 h-12" label={t('common.loading')} />
      )}
    </div>
  );
}
