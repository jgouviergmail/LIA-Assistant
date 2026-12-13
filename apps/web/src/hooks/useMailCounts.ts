'use client';

/**
 * What the mailbox leaves unread, kept fresh for the rail and the folder pane
 * (ADR-369, lot 4).
 *
 * The figures are polled, the listings never are: a listing reads every row. A hidden page
 * reads nothing, and coming back to it reads at once. A read state changed here moves the
 * figure on the spot, so that reading through a folder costs the provider no call; a message
 * sent elsewhere reads again the figures it may have changed (`figuresMoved`), since only the
 * provider knows what it left unread — and only those: Gmail counts one label per call, and
 * the whole pane read again after each act spent the account's provider budget until the next
 * act waited behind it (ADR-369 amendment 2026-12-09).
 *
 * One read is in flight at a time, the page's own first load apart: two quick acts would
 * otherwise send two reads that may land out of order, the older figure over the newer. What
 * the acts name meanwhile is asked once, in the next read, and a read of every figure asked
 * meanwhile takes the place of the reads of a few.
 */
import { useCallback, useEffect, useRef } from 'react';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import apiClient from '@/lib/api-client';
import type { MailCounts } from '@/lib/workbench/types';

const COUNTS_PATH = '/workbench/mail/counts';
/** How often a visible page asks. */
export const MAIL_COUNTS_EVERY_MS = 120_000;

export interface MailCountsState {
  /** Each folder's figure, by its id in the pane; undefined until read. */
  counts: Readonly<Record<string, number>> | undefined;
  /** Moves one figure on the spot, never below zero. */
  adjust: (folder: string, delta: number) => void;
  /** Reads every figure again; a failure leaves the last ones. */
  reread: () => void;
  /**
   * Reads again the figures an act may have changed, merged into the others, after the read in
   * flight (one at a time); none named asks nothing. A failure leaves the last ones.
   *
   * @param only - Their ids in the pane (`figuresMoved`).
   */
  rereadFigures: (only: readonly string[]) => void;
}

/** What waits for the read in flight: every figure, or the few the acts named meanwhile. */
interface Waiting {
  all: boolean;
  some: Set<string>;
}

/** @param enabled - Whether a mail provider is ready (nothing is read otherwise). */
export function useMailCounts(enabled: boolean): MailCountsState {
  const query = useApplicationAccountQuery<MailCounts>(COUNTS_PATH, 'WorkbenchMail', enabled);
  const { refetch, setData, acceptUpdate, data } = query;
  // What a read of a few merges into, kept outside the render (a ref written by an effect).
  const shown = useRef<MailCounts | undefined>(undefined);
  useEffect(() => {
    shown.current = data;
  }, [data]);
  // The queue of reads is an external system's memory, not render state: one read in flight.
  const waiting = useRef<Waiting>({ all: false, some: new Set() });
  const draining = useRef(false);
  const lifetime = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, []);

  const readFew = useCallback(
    async (folders: string[], signal: AbortSignal) => {
      try {
        const read = await apiClient.get<MailCounts>(COUNTS_PATH, {
          params: { folder: folders },
          signal,
        });
        if (signal.aborted) return;
        acceptUpdate(
          current => current && { ...current, counts: { ...current.counts, ...read.counts } }
        );
      } catch {
        // A failed read leaves the last figures; the next one says them.
      }
    },
    [acceptUpdate]
  );

  const drain = useCallback(async () => {
    const signal = lifetime.current?.signal;
    if (draining.current || signal === undefined) return;
    draining.current = true;
    const queue = waiting.current;
    try {
      while (!signal.aborted && (queue.all || queue.some.size > 0)) {
        if (queue.all || shown.current === undefined) {
          // Every figure, read now, says what every few asked so far would have.
          queue.all = false;
          queue.some.clear();
          await refetch().catch(() => undefined);
        } else {
          const folders = [...queue.some];
          queue.some.clear();
          await readFew(folders, signal);
        }
      }
    } finally {
      draining.current = false;
    }
  }, [readFew, refetch]);

  const reread = useCallback(() => {
    waiting.current.all = true;
    void drain();
  }, [drain]);

  const rereadFigures = useCallback(
    (only: readonly string[]) => {
      if (only.length === 0) return;
      for (const folder of only) waiting.current.some.add(folder);
      void drain();
    },
    [drain]
  );

  useEffect(() => {
    if (!enabled) return;
    const readWhenSeen = () => {
      if (document.visibilityState === 'visible') reread();
    };
    const timer = window.setInterval(readWhenSeen, MAIL_COUNTS_EVERY_MS);
    document.addEventListener('visibilitychange', readWhenSeen);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', readWhenSeen);
    };
  }, [enabled, reread]);

  const adjust = useCallback(
    (folder: string, delta: number) => {
      setData(current => {
        const figure = current?.counts[folder];
        if (!current || figure === undefined) return current;
        return { ...current, counts: { ...current.counts, [folder]: Math.max(0, figure + delta) } };
      });
    },
    [setData]
  );

  return { counts: query.data?.counts, adjust, reread, rereadFigures };
}
