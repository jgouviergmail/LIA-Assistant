'use client';

/**
 * Removing a card from the feed, and putting it back (ADR-422).
 *
 * The card leaves at once; the removal is then asked of the server, and a removal it refused
 * brings the card back and says so. A removal that landed offers « Undo » for a while, which puts
 * the card back the same way. What the server confirmed is written into the feed kept for the
 * next visit (`lib/feed/kept.ts`), so a removed card never shows there again.
 */
import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import { useApiMutation } from '@/hooks/useApiMutation';
import { keepCardRemoved } from '@/lib/feed/kept';
import type { FeedCard, FeedEntryRef } from '@/lib/feed/schemas';
import { feedCardKey } from '@/lib/feed/view';

/** How long « Undo » stays offered. */
export const FEED_UNDO_MS = 8000;

export interface UseFeedDismissalResult {
  /** The cards removed on this page, hidden before the next read drops them. */
  removed: ReadonlySet<string>;
  dismiss: (card: FeedCard) => Promise<void>;
}

/**
 * @param owner - The signed-in account, whose kept feed follows what the server confirmed.
 */
export function useFeedDismissal(owner?: string): UseFeedDismissalResult {
  const { t } = useTranslation();
  const { mutate } = useApiMutation<FeedEntryRef, unknown>({
    method: 'POST',
    componentName: 'useFeedDismissal',
  });
  const [removed, setRemoved] = useState<ReadonlySet<string>>(() => new Set());

  const mark = useCallback((key: string, gone: boolean) => {
    setRemoved(current => {
      const next = new Set(current);
      if (gone) next.add(key);
      else next.delete(key);
      return next;
    });
  }, []);

  const restore = useCallback(
    async (ref: FeedEntryRef) => {
      const key = feedCardKey(ref);
      mark(key, false);
      try {
        await mutate('/feed/entries/restore', ref);
        if (owner) keepCardRemoved(owner, ref, false);
      } catch {
        mark(key, true);
        toast.error(t('feed.restore_error'));
      }
    },
    [mutate, mark, t, owner]
  );

  const dismiss = useCallback(
    async (card: FeedCard) => {
      const ref: FeedEntryRef = { kind: card.kind, item_key: card.item_key };
      const key = feedCardKey(ref);
      mark(key, true);
      try {
        await mutate('/feed/entries/dismiss', ref);
        if (owner) keepCardRemoved(owner, ref, true);
        toast.success(t('feed.dismissed'), {
          action: { label: t('feed.undo'), onClick: () => void restore(ref) },
          duration: FEED_UNDO_MS,
        });
      } catch {
        mark(key, false);
        toast.error(t('feed.dismiss_error'));
      }
    },
    [mutate, mark, restore, t, owner]
  );

  return { removed, dismiss };
}
