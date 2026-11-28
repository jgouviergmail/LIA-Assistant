'use client';
import { useTranslation } from 'react-i18next';
import { smsReadErrorKey } from '@/lib/sms/read-error';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { MessageSquare } from '@/lib/icons';
import { ListSkeleton } from '@/components/ui/skeleton';
import { SmsMessageList } from './SmsMessageList';
import { SmsSearchGroups, SmsSenderThreads } from './SmsSenderThreads';
import type { SmsPage, SmsSenderPage } from '@/types/sms';
import type { Language } from '@/i18n/settings';
export function SmsArchiveResults({
  messages,
  senders,
  mode,
  loading,
  error,
  lng,
  timezone,
}: {
  messages: SmsPage | null;
  senders: SmsSenderPage | undefined;
  mode: 'day' | 'sender';
  loading: boolean;
  error: Error | null;
  lng: Language;
  timezone: string;
}) {
  const { t } = useTranslation();
  const current = messages ?? senders;
  return (
    <>
      {loading && !current && <ListSkeleton rows={3} label={t('common.loading')} />}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {t(smsReadErrorKey(error))}
        </p>
      )}
      {current?.total === 0 && (
        // What the archive holds stands on the page's ground (grounds alternate).
        <EmptyState
          icon={MessageSquare}
          description={t('sms.empty')}
          className="rounded-lg border bg-background"
        />
      )}
      {messages &&
        (mode === 'sender' ? (
          <SmsSearchGroups messages={messages.items} lng={lng} timezone={timezone} />
        ) : (
          <SmsMessageList
            messages={messages.items}
            lng={lng}
            timezone={timezone}
            eraseDays
            surface="background"
          />
        ))}
      {senders && <SmsSenderThreads senders={senders.items} lng={lng} timezone={timezone} />}
    </>
  );
}
export function SmsArchivePager({
  loading,
  hasPrevious,
  nextCursor,
  onPrevious,
  onNext,
}: {
  loading: boolean;
  hasPrevious: boolean;
  nextCursor?: string | null;
  onPrevious: () => void;
  onNext: (cursor: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap gap-2">
      {hasPrevious && (
        <Button
          variant="outline"
          aria-disabled={loading}
          onClick={() => {
            if (!loading) onPrevious();
          }}
        >
          {t('common.previous')}
        </Button>
      )}
      {nextCursor && (
        <Button
          variant="outline"
          aria-disabled={loading}
          onClick={() => {
            if (!loading) onNext(nextCursor);
          }}
        >
          {t('sms.load_more')}
        </Button>
      )}
    </div>
  );
}
