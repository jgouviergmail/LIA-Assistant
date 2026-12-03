'use client';

/**
 * What was created from the rows of a mail listing (owner, 2026-12-02): an event, a task, a
 * reminder made from a mail through its forms (« Ask LIA », the inbox analysis), each kind once.
 *
 * Read APART from the listing, as its reply marks are (`useMailReplyMarks`): a listing never
 * waits. The marks are LIA's own record (`record_sources`), no provider is read for them. Once a
 * page is on screen its rows are asked — a page at a time, each with its `Message-ID` so a mail a
 * move renamed is still met — and page one read again is asked again. A source kept for a mail
 * on screen (a reminder set from the reader) asks its row again at once. A read that fails marks
 * nothing: the marks never cost the list anything.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

import apiClient from '@/lib/api-client';
import {
  onSourceKept,
  type MailMarks,
  type RecordSourceKind,
} from '@/lib/workbench/record-sources';
import type { MailSummary } from '@/lib/workbench/types';

const MAIL_MARKS = '/workbench/record-sources/mail-marks';

/** The marks read so far, and the read of page one they belong to. */
interface Shown {
  read: number;
  marks: ReadonlyMap<string, readonly RecordSourceKind[]>;
}

/** What one read of page one asks: cut short when the page is read again. */
interface Session {
  read: number;
  transport: AbortController;
  /** The rows already asked: each is asked once per read of the page, again once a source is kept. */
  asked: Set<string>;
}

const NOTHING: Shown = { read: 0, marks: new Map() };

/** `shown` after a request answered: the rows asked take their marks, a row with none loses any. */
function answered(
  shown: Shown,
  read: number,
  asked: readonly string[],
  items: MailMarks['items']
): Shown {
  const marks = new Map(shown.read === read ? shown.marks : undefined);
  for (const id of asked) marks.delete(id);
  for (const item of items) {
    if (Array.isArray(item.kinds) && item.kinds.length > 0) marks.set(item.id, item.kinds);
  }
  return { read, marks };
}

/**
 * @param enabled - Whether the page lists mails something can be made from.
 * @param read - Which read of page one the rows come from (`useWorkbenchPage`); zero while
 *   nothing is shown.
 * @param rows - The rows on screen.
 * @param pageSize - How many rows one request names (the published page size).
 * @returns What was created from each row's mail, when anything was.
 */
export function useMailRecordMarks(
  enabled: boolean,
  read: number,
  rows: readonly MailSummary[],
  pageSize: number
): (message: MailSummary) => readonly RecordSourceKind[] | undefined {
  const [shown, setShown] = useState<Shown>(NOTHING);
  // Bumped when a request settles or a source is kept: the rows still unasked are asked next.
  const [round, setRound] = useState(0);
  const session = useRef<Session | null>(null);
  // The rows as a request names them: a row changed on screen keeps its key.
  const rowsKey = JSON.stringify(rows.map(row => [row.id, row.rfc_id ?? null]));

  // One session per read of page one, opened before the rows below are asked.
  useEffect(() => {
    if (!enabled) return;
    const opened: Session = { read, transport: new AbortController(), asked: new Set() };
    session.current = opened;
    return () => {
      opened.transport.abort();
      if (session.current === opened) session.current = null;
    };
  }, [enabled, read]);

  // A source kept for a mail of the page: its row is asked again.
  useEffect(
    () =>
      onSourceKept(messageId => {
        const current = session.current;
        if (current === null || !current.asked.delete(messageId)) return;
        setRound(count => count + 1);
      }),
    []
  );

  useEffect(() => {
    const current = session.current;
    if (current === null) return;
    const refs = (JSON.parse(rowsKey) as [string, string | null][])
      .filter(([id]) => !current.asked.has(id))
      .slice(0, pageSize);
    if (refs.length === 0) return;
    for (const [id] of refs) current.asked.add(id);
    const { signal } = current.transport;
    apiClient
      .post<MailMarks>(
        MAIL_MARKS,
        { messages: refs.map(([id, rfc_id]) => ({ id, rfc_id })) },
        { signal }
      )
      .then(answer => {
        if (signal.aborted) return;
        // An answer of another shape marks nothing: the page never depends on its marks.
        const items = Array.isArray(answer?.items) ? answer.items : [];
        const names = refs.map(([id]) => id);
        setShown(held => answered(held, current.read, names, items));
      })
      // Fail-open: a mailbox that cannot be opened marks nothing.
      .catch(() => undefined)
      .finally(() => setRound(count => count + 1));
  }, [enabled, read, rowsKey, pageSize, round]);

  return useCallback(
    (message: MailSummary) => (enabled ? shown.marks.get(message.id) : undefined),
    [enabled, shown]
  );
}
