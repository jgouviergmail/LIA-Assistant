'use client';

/**
 * The inbox analysis above the Tools' mailbox: one panel read, and the analysis' own acts.
 *
 * The panel is the account's (`useApplicationAccountQuery`): its filter and its page are
 * query parameters, the counts always the whole set's (ADR-185). It is read again, in place,
 * when the server says it changed (the person's channel, `MAIL_ANALYSIS_SIGNAL`), after an
 * act, and when the person refreshes the tool — never by polling. Once per visit, with the
 * analysis on and offered, it asks a read of the mailbox: the screen opened, the next sweep
 * reads it (`POST /mail-analysis/read`).
 *
 * An act answers how it went and never rejects: removing mails — a row's, or a section's —
 * or asking a failed one again changes the page at once with the counts it moves
 * (`withoutRow`, `retried`, exact), then reads the panel again; a refusal puts the page back
 * as it was. Removing is an act on a SELECTION (one request, charged once by its size). A mail
 * put in the trash goes through the Tools' own act, which tells the analysis itself
 * (2026-12-03): its row leaves the page at once. The page grows by
 * `MAIL_ANALYSIS_PAGE` up to the API's bound. The person's settings — the analysis on or off,
 * a mail's first document read or not — and the whole inbox, analysed or analysed again, are
 * asked, then the panel read again.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { filed, retried, withoutRow } from '@/lib/workbench/mail-analysis';
import type { RereadOptions } from '@/lib/workbench/types';
import { useMailAnalysisSignalStore } from '@/stores/mailAnalysisStore';
import type {
  MailLabel,
  MailAnalysisAct,
  MailAnalysisPanel,
  MailAnalysisSettingsUpdate,
  MailAnalysisWholeInbox,
  MailCategory,
} from '@/types/mail-analysis';

const PANEL = '/mail-analysis';
const COMPONENT = 'MailAnalysisBar';
/** How many rows a page adds. */
export const MAIL_ANALYSIS_PAGE = 25;
/** The most rows the API returns at once (`MAIL_ANALYSIS_PANEL_PAGE_MAX`). */
export const MAIL_ANALYSIS_PAGE_MAX = 200;

const DONE: MailAnalysisAct = { done: true };

export interface MailAnalysisState {
  panel: MailAnalysisPanel | undefined;
  /** The first read has not answered yet (a refresh never sets it again). */
  firstLoad: boolean;
  /** A re-read of a panel already shown is on its way: what is shown stays. */
  refreshing: boolean;
  /** A read of the panel is on its way, whatever is shown meanwhile (a retry included). */
  reading: boolean;
  error: Error | null;
  category: MailCategory | null;
  /** Shows the rows of one category, or every row. */
  setCategory: (category: MailCategory | null) => void;
  /** More rows are listed than the page shows, and the API can send them. */
  canShowMore: boolean;
  showMore: () => void;
  /** Rows whose act is on its way (they take no second one). */
  pending: ReadonlySet<string>;
  /** A change of the person's settings is on its way. */
  switching: boolean;
  /** Turns the analysis on, or off — always possible, whatever the operator's switch says. */
  setEnabled: (enabled: boolean) => Promise<MailAnalysisAct>;
  /** Whether the beginning of a mail's first document is read with it. */
  setAttachmentText: (read: boolean) => Promise<MailAnalysisAct>;
  /** Removes mails from the analysis: a row's, or a section's. */
  dismiss: (rowIds: readonly string[]) => Promise<MailAnalysisAct>;
  retry: (rowId: string) => Promise<MailAnalysisAct>;
  /**
   * Gives a mail the person's category — every mail of its sender, present and to come, when
   * `remember` —, then reads the panel again: where it stands, and the counts, are the API's.
   */
  correct: (rowId: string, category: MailCategory, remember: boolean) => Promise<MailAnalysisAct>;
  /**
   * Puts rows' mails in the trash through the Tools' own act, which says which went (and
   * tells its own refusals); the rows of those that went leave the panel at once and the
   * server is told.
   */
  trash: (
    rowIds: readonly string[],
    putInTrash: (messageIds: string[]) => Promise<readonly string[]>
  ) => Promise<void>;
  /**
   * Files a row's mail under the label the analysis proposes, through the Tools' own act
   * (which tells its own refusals): under a label the row stays, its proposal settled; into a
   * folder it leaves the inbox and the panel. The act told the analysis itself.
   */
  file: (
    rowId: string,
    fileIt: (messageId: string, label: MailLabel) => Promise<boolean>
  ) => Promise<void>;
  /** The whole inbox read and analysed; with `again`, everything analysed sorted again too. */
  askWholeInbox: (again: boolean) => Promise<MailAnalysisAct>;
  /**
   * Stops the analysis under way: the mails being analysed are finished, no other is taken
   * until it is resumed; the mailbox is still read.
   */
  stop: () => Promise<MailAnalysisAct>;
  /** Resumes an analysis the person stopped. */
  resume: () => Promise<MailAnalysisAct>;
  /** Re-reads the panel; asked by the person, it also asks a read of the mailbox. */
  refresh: (options?: RereadOptions) => Promise<void>;
}

export function useMailAnalysis(mounted: boolean): MailAnalysisState {
  const [category, setCategoryState] = useState<MailCategory | null>(null);
  const [limit, setLimit] = useState(MAIL_ANALYSIS_PAGE);
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());
  // What a second click reads: state would still say « free » until the next render.
  const inFlight = useRef(new Set<string>());
  const [switching, setSwitching] = useState(false);
  const switchingNow = useRef(false);
  const params = useMemo(() => (category ? { limit, category } : { limit }), [limit, category]);
  const query = useApplicationAccountQuery<MailAnalysisPanel>(
    PANEL,
    COMPONENT,
    mounted,
    undefined,
    { params }
  );
  const { data: panel, refetch, acceptUpdate } = query;
  // A re-read that fails keeps what is shown; the query says the failure (`error`).
  const reread = useCallback(() => refetch().catch(() => undefined), [refetch]);
  const { mutate: post } = useApiMutation<undefined, void>({
    method: 'POST',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: select } = useApiMutation<{ row_ids: string[] }, { row_ids: string[] }>({
    method: 'POST',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: put } = useApiMutation<{ category: MailCategory; remember: boolean }, void>({
    method: 'PUT',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: patch } = useApiMutation<MailAnalysisSettingsUpdate, void>({
    method: 'PATCH',
    componentName: COMPONENT,
    retainResponse: false,
  });
  const { mutate: ask } = useApiMutation<{ again: boolean }, void>({
    method: 'POST',
    componentName: COMPONENT,
    retainResponse: false,
  });

  // The server said what the panel shows changed: read it again, in place.
  const signal = useMailAnalysisSignalStore(state => state.refreshRequests);
  const heard = useRef(signal);
  useEffect(() => {
    if (signal === heard.current) return;
    heard.current = signal;
    if (mounted) void reread();
  }, [signal, mounted, reread]);

  // The screen opened with the analysis on: the next sweep reads the mailbox, once a visit.
  const asked = useRef(false);
  const readable = Boolean(panel?.enabled && panel.available);
  useEffect(() => {
    if (!readable || asked.current) return;
    asked.current = true;
    post(`${PANEL}/read`).catch(() => {
      // Asked again by the person's refresh; the poll reads the mailbox meanwhile.
    });
  }, [readable, post]);

  const setCategory = useCallback((next: MailCategory | null) => {
    setCategoryState(next);
    setLimit(MAIL_ANALYSIS_PAGE);
  }, []);

  const canShowMore = Boolean(
    panel && panel.rows.length < panel.matching && limit < MAIL_ANALYSIS_PAGE_MAX
  );
  const showMore = useCallback(
    () => setLimit(current => Math.min(current + MAIL_ANALYSIS_PAGE, MAIL_ANALYSIS_PAGE_MAX)),
    []
  );

  /** Rows an act holds: they take no second one until it ends. */
  const hold = useCallback((rowIds: readonly string[]): string[] => {
    const free = rowIds.filter(id => !inFlight.current.has(id));
    free.forEach(id => inFlight.current.add(id));
    if (free.length > 0) setPending(current => new Set([...current, ...free]));
    return free;
  }, []);
  const release = useCallback((rowIds: readonly string[]) => {
    rowIds.forEach(id => inFlight.current.delete(id));
    setPending(current => {
      const next = new Set(current);
      rowIds.forEach(id => next.delete(id));
      return next;
    });
  }, []);

  /** One act on rows: at once on the page, then read again; a refusal puts it back. */
  const rowsAct = useCallback(
    async (
      rowIds: readonly string[],
      ask: (rowIds: string[]) => Promise<unknown>,
      shown: (current: MailAnalysisPanel, id: string) => MailAnalysisPanel
    ): Promise<MailAnalysisAct> => {
      const free = hold(rowIds);
      if (free.length === 0) return DONE;
      const before = panel;
      acceptUpdate(current => (current ? free.reduce(shown, current) : current));
      try {
        await ask(free);
        return DONE;
      } catch (error) {
        acceptUpdate(() => before);
        return { done: false, error };
      } finally {
        release(free);
        void reread();
      }
    },
    [panel, acceptUpdate, hold, release, reread]
  );

  const dismiss = useCallback(
    (rowIds: readonly string[]) =>
      rowsAct(rowIds, ids => select(`${PANEL}/items/dismiss`, { row_ids: ids }), withoutRow),
    [rowsAct, select]
  );
  const retry = useCallback(
    (rowId: string) => rowsAct([rowId], () => post(`${PANEL}/items/${rowId}/retry`), retried),
    [rowsAct, post]
  );

  const correct = useCallback(
    (rowId: string, category: MailCategory, remember: boolean) =>
      rowsAct(
        [rowId],
        () => put(`${PANEL}/items/${rowId}/category`, { category, remember }),
        // Nothing moved before the answer: the row's place and the counts are read again.
        current => current
      ),
    [rowsAct, put]
  );

  const trash = useCallback(
    async (
      rowIds: readonly string[],
      putInTrash: (messageIds: string[]) => Promise<readonly string[]>
    ) => {
      const free = hold(rowIds);
      const rows = (panel?.rows ?? []).filter(row => free.includes(row.id));
      let went: readonly string[] = [];
      try {
        if (rows.length > 0) went = await putInTrash(rows.map(row => row.message_id));
      } finally {
        release(free);
      }
      // The Tools' act told the analysis itself (`shared/inbox_moves`, 2026-12-03): the rows of
      // the mails that went leave the page at once, the counts they move with them. A mail the
      // act refused (it told why) is still in the inbox: its row stays.
      const left = rows.filter(row => went.includes(row.message_id)).map(row => row.id);
      if (left.length === 0) return;
      acceptUpdate(current => (current ? left.reduce(withoutRow, current) : current));
      await reread();
    },
    [panel, hold, release, acceptUpdate, reread]
  );

  const file = useCallback(
    async (rowId: string, fileIt: (messageId: string, label: MailLabel) => Promise<boolean>) => {
      const free = hold([rowId]);
      const row = (panel?.rows ?? []).find(item => free.includes(item.id));
      let done = false;
      try {
        if (row?.label) done = await fileIt(row.message_id, row.label);
      } finally {
        release(free);
      }
      if (!done || !row) return;
      acceptUpdate(current => (current ? filed(current, row.id) : current));
      await reread();
    },
    [panel, hold, release, acceptUpdate, reread]
  );

  const saveSettings = useCallback(
    async (change: MailAnalysisSettingsUpdate): Promise<MailAnalysisAct> => {
      if (switchingNow.current) return DONE;
      switchingNow.current = true;
      setSwitching(true);
      try {
        await patch(`${PANEL}/settings`, change);
      } catch (error) {
        return { done: false, error };
      } finally {
        switchingNow.current = false;
        setSwitching(false);
      }
      await reread();
      return DONE;
    },
    [patch, reread]
  );
  const setEnabled = useCallback((enabled: boolean) => saveSettings({ enabled }), [saveSettings]);
  const setAttachmentText = useCallback(
    (read: boolean) => saveSettings({ attachment_text_enabled: read }),
    [saveSettings]
  );

  const askWholeInbox = useCallback(
    async (again: boolean): Promise<MailAnalysisAct> => {
      try {
        await ask(`${PANEL}/whole-inbox`, { again });
      } catch (error) {
        return { done: false, error };
      }
      await reread();
      return DONE;
    },
    [ask, reread]
  );

  /** One act on the whole analysis, then the panel read again; said, never thrown. */
  const analysisAct = useCallback(
    async (endpoint: string): Promise<MailAnalysisAct> => {
      if (switchingNow.current) return DONE;
      switchingNow.current = true;
      setSwitching(true);
      try {
        await post(endpoint);
      } catch (error) {
        return { done: false, error };
      } finally {
        switchingNow.current = false;
        setSwitching(false);
      }
      await reread();
      return DONE;
    },
    [post, reread]
  );
  const stop = useCallback(() => analysisAct(`${PANEL}/stop`), [analysisAct]);
  const resume = useCallback(() => analysisAct(`${PANEL}/resume`), [analysisAct]);

  const refresh = useCallback(
    async (options?: RereadOptions) => {
      if (!mounted) return;
      if (!options?.unasked && readable) {
        await post(`${PANEL}/read`).catch(() => undefined);
      }
      await reread();
    },
    [mounted, readable, post, reread]
  );

  return {
    panel,
    firstLoad: mounted && panel === undefined && !query.error,
    // Any read while a panel is on screen: a new category's or a re-read of this one.
    refreshing: panel !== undefined && (query.loading || query.refreshing),
    reading: query.loading || query.refreshing,
    error: query.error,
    category,
    setCategory,
    canShowMore,
    showMore,
    pending,
    switching,
    setEnabled,
    setAttachmentText,
    dismiss,
    retry,
    correct,
    trash,
    file,
    askWholeInbox,
    stop,
    resume,
    refresh,
  };
}

/** What analysing the whole inbox would take, read while the person decides. */
export function useWholeInboxEstimate(open: boolean) {
  return useApiQuery<MailAnalysisWholeInbox>(`${PANEL}/whole-inbox`, {
    componentName: COMPONENT,
    enabled: open,
    deps: [open],
  });
}
