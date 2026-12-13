'use client';

/**
 * The banner's unread notices (ADR-406): read, mark one as read, mark all as read.
 *
 * ONE read per change: the page re-reads when the person's channel says the banner
 * changed (`notices_changed`, after the server's commit — a notice queued beside a
 * notification, or one read on another tab or device) and when a dropped channel comes
 * back (it may have missed one). Marking as read shows at once (the notice leaves, the
 * total drops) and the server's answer settles it; a failed write reads the page again,
 * so the screen never keeps a state the server refused.
 *
 * The total it read is published to the companion's badge (decision Q3): one exact
 * figure for both, never a count of its own.
 */

import { useCallback, useEffect } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useNoticeSignalStore } from '@/stores/noticeStore';
import { logger } from '@/lib/logger';
import type { Notice, NoticePage } from '@/types/notifications';

/** One read brings the newest notices; the banner browses them one by one. */
export const NOTICE_PAGE_SIZE = 20;

export interface UseNoticesResult {
  /** The newest notices and the exact total; `undefined` while not known yet. */
  page: NoticePage | undefined;
  error: Error | null;
  /** The first read of a known shape is in flight (a re-read keeps the page shown). */
  loading: boolean;
  /**
   * Take one notice out of the banner (the record it points at stays). Resolves whether
   * the server agreed; a refusal reads the page again, so the notice comes back.
   */
  dismiss: (notice: Notice) => Promise<boolean>;
  /** Take out every notice that had arrived when the page was read; resolves as `dismiss`. */
  dismissAll: () => Promise<boolean>;
}

export function useNotices(enabled: boolean): UseNoticesResult {
  const refreshRequests = useNoticeSignalStore(state => state.refreshRequests);
  const setTotal = useNoticeSignalStore(state => state.setTotal);

  const { data, error, loading, refetch, acceptUpdate } = useApplicationAccountQuery<NoticePage>(
    '/notifications/notices',
    'useNotices',
    enabled,
    undefined,
    {
      params: { limit: NOTICE_PAGE_SIZE },
      refreshOn: [refreshRequests],
    }
  );
  useEffect(() => {
    setTotal(enabled && data ? data.total : null);
  }, [enabled, data, setTotal]);
  useEffect(() => () => setTotal(null), [setTotal]);

  const { mutate: remove } = useApiMutation<undefined, undefined>({
    method: 'DELETE',
    componentName: 'useNotices',
    retainResponse: false,
  });
  const { mutate: removeAll } = useApiMutation<{ up_to: string }, { dismissed: number }>({
    method: 'POST',
    componentName: 'useNotices',
    retainResponse: false,
  });

  const settle = useCallback(
    async (write: () => Promise<unknown>): Promise<boolean> => {
      try {
        await write();
        return true;
      } catch (failure) {
        // Refused or lost: the server's state is the one to show.
        logger.warn('notice_dismissal_failed', {
          component: 'useNotices',
          errorType: failure instanceof Error ? failure.name : typeof failure,
        });
        await refetch();
        return false;
      }
    },
    [refetch]
  );

  const dismiss = useCallback(
    async (notice: Notice) => {
      // The last notice loaded while more remain: once it is gone, the next ones are read,
      // whether or not the person's channel says so.
      const drained =
        data !== undefined && data.total > 1 && data.items.every(item => item.id === notice.id);
      acceptUpdate(current => {
        // A second press on a notice already gone takes nothing more off the total.
        if (!current?.items.some(item => item.id === notice.id)) return current;
        return {
          ...current,
          items: current.items.filter(item => item.id !== notice.id),
          total: Math.max(0, current.total - 1),
        };
      });
      const done = await settle(() =>
        remove(`/notifications/notices/${encodeURIComponent(notice.id)}`)
      );
      if (done && drained) await refetch();
      return done;
    },
    [acceptUpdate, data, refetch, remove, settle]
  );

  const dismissAll = useCallback(async () => {
    const upTo = data?.as_of;
    if (!upTo) return false;
    acceptUpdate(current => (current ? { ...current, items: [], total: 0 } : current));
    // Bounded by the page's instant: a notice arriving meanwhile stays (and is re-read).
    return settle(() => removeAll('/notifications/notices/dismiss', { up_to: upTo }));
  }, [acceptUpdate, data?.as_of, removeAll, settle]);

  return { page: data, error, loading, dismiss, dismissAll };
}
