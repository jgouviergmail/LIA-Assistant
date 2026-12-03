'use client';

import { useRef, useState } from 'react';
import { Bell, X } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { BriefingCard } from '../BriefingCard';
import type { CardItemAction } from './CardItemActions';
import { CardItemRow } from './CardItemRow';
import { chatDraftHref } from '@/lib/chat-href';
import { useDashboardChat } from '../DashboardNavigation';
import { haptic } from '@/lib/haptics';
import { useApiMutation } from '@/hooks/useApiMutation';
import type { CardSection, ReminderItem, RemindersData } from '@/types/briefing';

interface RemindersCardProps {
  section: CardSection<RemindersData>;
  isRefreshing: boolean;
  onRefresh: () => void;
  /** Reload after a successful mutation, independently of manual refresh feedback. */
  onInvalidate?: () => void;
  staggerIndex?: number;
}

/**
 * Reminders on the briefing, now with the one action the card could not
 * perform honestly.
 *
 * Reading is unchanged: the row opens the chat plainly (the reminder fires on
 * its own; no prefilled intent is needed).
 *
 * **Cancelling names the reminder by its id.** The agent path resolves its
 * target through the model, from a content substring — two reminders worded
 * alike and the wrong one goes. The HITL draft that guarded it is replaced,
 * not removed: the confirmation moves to an `AlertDialog` on the card, exactly
 * like deleting a routine. A deletion still asks before it acts; it simply
 * asks where the reader already is.
 *
 * Rows without an id (payloads cached before the field existed) keep their
 * reading affordance and offer no cancel: an action we cannot target exactly
 * is the ambiguity this replaces.
 */
export function RemindersCard({
  section,
  isRefreshing,
  onRefresh,
  onInvalidate,
  staggerIndex,
}: RemindersCardProps) {
  const { i18n } = useTranslation();
  const openChat = useDashboardChat();
  const lng = (i18n.language || 'fr').split('-')[0];
  return (
    <BriefingCard<RemindersData>
      kind="reminders"
      titleKey="dashboard.briefing.cards.reminders.title"
      icon={<Bell className="h-5 w-5" />}
      tone="amber"
      section={section}
      isRefreshing={isRefreshing}
      onRefresh={onRefresh}
      emptyStateKey="dashboard.briefing.cards.reminders.empty"
      renderContent={data => (
        <RemindersContent
          data={data}
          onOpenChat={() => openChat(chatDraftHref(lng))}
          onCancelled={onInvalidate ?? onRefresh}
        />
      )}
      staggerIndex={staggerIndex}
    />
  );
}

function RemindersContent({
  data,
  onOpenChat,
  onCancelled,
}: {
  data: RemindersData;
  onOpenChat: () => void;
  /** Reload from the server rather than guessing the new list. */
  onCancelled: () => void;
}) {
  const { t } = useTranslation();
  const [pending, setPending] = useState<ReminderItem | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const { mutate } = useApiMutation<void, void>({
    method: 'DELETE',
    componentName: 'RemindersCard',
  });

  const confirmCancel = async () => {
    if (!pending?.id) return;
    const target = pending;
    setPending(null);
    try {
      await mutate(`/reminders/${target.id}`);
      haptic('confirm');
      toast.success(t('dashboard.briefing.actions.cancel_reminder_done'));
      // Take focus BEFORE asking for the refetch, while the row the dialog
      // was opened from still exists: Radix restores focus to that trigger,
      // and a moment later the refetch removes it, dropping the keyboard user
      // on <body>. The card's own named region is the anchor — it outlives
      // every row, including the last one.
      listRef.current?.closest<HTMLElement>('[role="region"]')?.focus();
      onCancelled();
    } catch {
      // Never a silent failure: the reminder will still fire, and the reader
      // must know their cancellation did not take.
      toast.error(t('common.error'));
    }
  };

  return (
    <>
      <ul ref={listRef} className="space-y-1.5" role="list">
        {data.items.map((reminder, index) => {
          const actions: CardItemAction[] = reminder.id
            ? [
                {
                  icon: X,
                  label: t('dashboard.briefing.actions.cancel_reminder'),
                  onSelect: () => setPending(reminder),
                },
              ]
            : [];
          return (
            // QW-9: reminders open the chat plainly (product decision — the
            // reminder will fire on its own; no prefilled intent needed).
            <CardItemRow
              key={reminder.id ?? index}
              ariaLabel={t('dashboard.briefing.intents.reminder_aria')}
              // `line-clamp-2` cuts at two lines; the bubble carries the whole
              // sentence, which is the one thing a reminder IS.
              tooltip={reminder.content}
              onSelect={onOpenChat}
              contentClassName="flex flex-col gap-1.5 leading-snug"
              actions={actions}
            >
              <span className="flex items-center gap-1.5 text-xs font-medium text-amber-700 dark:text-amber-300 tabular-nums">
                <Bell className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                {reminder.trigger_at_local}
              </span>
              <span className="line-clamp-2 break-words text-sm font-semibold text-foreground/90">
                {reminder.content}
              </span>
              <span className="text-xs text-muted-foreground">
                {t(
                  reminder.repeats
                    ? 'dashboard.briefing.cards.reminders.recurring'
                    : 'dashboard.briefing.cards.reminders.one_off'
                )}
              </span>
            </CardItemRow>
          );
        })}
      </ul>

      <AlertDialog open={pending !== null} onOpenChange={open => !open && setPending(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {t('dashboard.briefing.actions.cancel_reminder_title')}
            </AlertDialogTitle>
            {/* The reminder's own words: confirming a deletion without naming
                what disappears asks the reader to trust their memory.

                And a REPEATING reminder is a series: cancelling from this card
                deletes the row, so every future occurrence goes with it. The
                card shows one line and would otherwise look like it removes
                one occurrence. */}
            <AlertDialogDescription>
              {t(
                pending?.repeats
                  ? 'dashboard.briefing.actions.cancel_reminder_series_description'
                  : 'dashboard.briefing.actions.cancel_reminder_description',
                { content: pending?.content ?? '' }
              )}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={() => void confirmCancel()} variant="destructive">
              {t('common.confirm')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
