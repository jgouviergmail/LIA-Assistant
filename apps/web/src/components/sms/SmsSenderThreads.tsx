'use client';
import { useCallback, useState } from 'react';
import { MessageSquareText } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { useSmsArchive } from '@/hooks/useSmsArchive';
import { Button } from '@/components/ui/button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Disclosure } from '@/components/ui/disclosure';
import { SmsMessageList } from './SmsMessageList';
import { SmsEraseButton } from './SmsErasure';
import type { SmsMessage, SmsSender } from '@/types/sms';
import type { Language } from '@/i18n/settings';

function SenderMessages({
  sender,
  lng,
  timezone,
}: {
  sender: SmsSender;
  lng: Language;
  timezone: string;
}) {
  const { t } = useTranslation();
  const [cursor, setCursor] = useState<string | undefined>();
  const resetCursor = useCallback(() => setCursor(undefined), []);
  const list = useSmsArchive({ sender_id: sender.id, cursor, limit: 20 }, true, resetCursor);
  // Newest first, like every SMS list (owner, 2026-11-19): older pages load below, where the
  // older messages are. A thread carries no answer field (owner, 2026-11-24): « New SMS » writes
  // to anyone, and a received SMS keeps its own « Reply ».
  const items = list.data?.items ?? [];
  return (
    <div className="space-y-3 py-3" aria-busy={list.loading}>
      <SmsEraseButton
        kind="sender"
        target={sender.display_name}
        scope={() => ({ sender_id: sender.id })}
      />
      {cursor && (
        <Button variant="outline" onClick={() => setCursor(undefined)}>
          {t('sms.load_latest')}
        </Button>
      )}
      {list.loading && !list.data && <ListSkeleton rows={3} label={t('common.loading')} />}
      {list.error && (
        <p role="alert" className="text-sm text-destructive">
          {t('sms.unavailable')}
        </p>
      )}
      {list.data && <SmsMessageList messages={items} lng={lng} timezone={timezone} />}
      {list.data?.next_cursor && (
        <Button variant="outline" onClick={() => setCursor(list.data?.next_cursor ?? undefined)}>
          {t('sms.load_older')}
        </Button>
      )}
    </div>
  );
}
export function SmsSenderThreads({
  senders,
  lng,
  timezone,
}: {
  senders: readonly SmsSender[];
  lng: Language;
  timezone: string;
}) {
  return (
    <div className="space-y-3">
      {senders.map(sender => (
        <Disclosure
          key={sender.id}
          icon={MessageSquareText}
          title={sender.display_name}
          description={sender.display_name !== sender.sender ? sender.sender : undefined}
          badge={sender.total}
          surface="nested"
        >
          <SenderMessages sender={sender} lng={lng} timezone={timezone} />
        </Disclosure>
      ))}
    </div>
  );
}
/** Filtered sender groups describe this bounded search page, never a global total. */
export function SmsSearchGroups({
  messages,
  lng,
  timezone,
}: {
  messages: readonly SmsMessage[];
  lng: Language;
  timezone: string;
}) {
  const { t } = useTranslation();
  // A person, whatever spelling their SMS came under and whatever was sent to them.
  const groups = new Map<string, SmsMessage[]>();
  for (const message of messages) {
    const key = message.relation_key ?? message.sender;
    const group = groups.get(key) ?? [];
    group.push(message);
    groups.set(key, group);
  }
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted-foreground">{t('sms.page_groups')}</p>
      {[...groups].map(([sender, items]) => (
        <Disclosure
          key={sender}
          icon={MessageSquareText}
          title={items[0]?.display_name ?? sender}
          badge={items.length}
          defaultOpen
          surface="nested"
        >
          <div className="py-3">
            {items[0] && (
              <SmsEraseButton
                kind="sender"
                target={sender}
                scope={() => ({ sender_id: items[0].id })}
              />
            )}
            <SmsMessageList messages={items} lng={lng} timezone={timezone} />
          </div>
        </Disclosure>
      ))}
    </div>
  );
}
