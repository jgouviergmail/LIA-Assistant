import { create } from 'zustand';

/**
 * The person's channel event saying their banner changed: a notice was queued beside a
 * notification, or one was read on another tab or device (ADR-406). Its name is the
 * API's (`domains/notifications/notice_signal.NOTICES_CHANGED`).
 */
export const NOTICES_CHANGED = 'notices_changed';

interface NoticeSignalState {
  /** How many times the server said the banner changed: the owning hook compares it. */
  refreshRequests: number;
  /** The banner changed, or the channel was down and may have missed it: read it again. */
  requestRefresh: () => void;
  /** The exact number of unread notices as the banner last read it (null: not known yet). */
  total: number | null;
  /** The banner publishes what it read; the companion's badge shows it (decision Q3). */
  setTotal: (total: number | null) => void;
}

/** Ephemeral, never persisted: the counter only grows, the banner reads the total. */
export const useNoticeSignalStore = create<NoticeSignalState>(set => ({
  refreshRequests: 0,
  requestRefresh: () => set(state => ({ refreshRequests: state.refreshRequests + 1 })),
  total: null,
  setTotal: total => set(state => (state.total === total ? state : { total })),
}));
