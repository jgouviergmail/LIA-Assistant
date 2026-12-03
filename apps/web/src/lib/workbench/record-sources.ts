/**
 * The source of a record of the Tools: the mail an event, a task or a reminder was created or
 * changed from (the « Source » badge, 2026-11-25). The record keeps no link to the mail: LIA
 * keeps the source (`/workbench/record-sources`), recorded when the person SAVES the form a mail
 * opened — never at the click — and the badge finds the mail again wherever it went.
 *
 * A change has no form of its own to carry the mail: the proposal that opens a record where it
 * lives leaves a pending source for THAT record, held in the page for a short while like a
 * handoff, and the edit of that record saved within it takes it, once.
 */
import { APPLICATION_HANDOFF_TTL_MS } from '@/lib/constants';

/** The mail a form was opened on: its id in the mailbox read now. */
export interface MailSourceRef {
  message_id: string;
}

export type RecordSourceKind = 'event' | 'task' | 'reminder';
export type RecordSourceAct = 'created' | 'modified';

/** A record as its tool names it: its calendar or task list (empty for a reminder), its id. */
export interface RecordRef {
  kind: RecordSourceKind;
  container: string;
  id: string;
}

/** One mail a record came from, as its badge says it. */
export interface RecordSource {
  id: string;
  record_id: string;
  act: RecordSourceAct;
  /** Who wrote the mail: a name, else an address; may be empty. */
  sender: string;
  /** Its subject; may be empty. */
  subject: string;
  received_at: string | null;
  recorded_at: string;
}

/** Where the way back found the mail. */
export type WayBackStatus = 'here' | 'trash' | 'gone' | 'elsewhere' | 'unread';

export interface MailWayBack {
  status: WayBackStatus;
  /** Its id now, to open it; only when it was found. */
  message_id: string | null;
}

interface PendingChange {
  readonly owner: string;
  readonly record: RecordRef;
  readonly source: MailSourceRef;
  readonly expiresAt: number;
}

let pending: PendingChange | null = null;

/** The record's identity: a reminder names no container, an event or a task does. */
function sameRecord(left: RecordRef, right: RecordRef): boolean {
  return (
    left.kind === right.kind &&
    left.id === right.id &&
    (left.container === right.container || left.container === '' || right.container === '')
  );
}

/**
 * Leaves the mail a change of `record` comes from, for the edit the person may save; the last
 * one offered wins.
 *
 * @param account - Whose page it is held in.
 * @param record - The record the proposal opens.
 * @param source - The mail it was proposed from.
 * @param now - The instant (tests).
 */
export function offerChange(
  account: string,
  record: RecordRef,
  source: MailSourceRef,
  now: number = Date.now()
): void {
  pending = { owner: account, record, source, expiresAt: now + APPLICATION_HANDOFF_TTL_MS };
}

/**
 * @param account - Whose page saves the edit.
 * @param record - The record whose edit was just saved.
 * @param now - The instant (tests).
 * @returns The mail its change comes from, once; null when no proposal opened that record.
 */
export function takeChange(
  account: string,
  record: RecordRef,
  now: number = Date.now()
): MailSourceRef | null {
  const offered = pending;
  if (!offered) return null;
  if (offered.expiresAt <= now) {
    pending = null;
    return null;
  }
  if (offered.owner !== account || !sameRecord(offered.record, record)) return null;
  pending = null;
  return offered.source;
}

/** Forgets whatever was offered (a sign-out, a test). */
export function forgetChanges(): void {
  pending = null;
}

/**
 * What a page of mails marks: each kind created from a mail, once (owner, 2026-12-02).
 * `MailMarks` of `POST /workbench/record-sources/mail-marks`.
 */
export interface MailMark {
  id: string;
  /** Events, tasks, reminders, in that order, each once. */
  kinds: RecordSourceKind[];
}

export interface MailMarks {
  items: MailMark[];
}

type KeptListener = (messageId: string) => void;

const keptListeners = new Set<KeptListener>();

/**
 * Says a source was kept for a mail, so the page that lists it reads its marks again: a reminder
 * set from the reader shows on its row at once.
 *
 * @param messageId - The mail the record came from, as its form named it.
 */
export function noteSourceKept(messageId: string): void {
  for (const listener of keptListeners) listener(messageId);
}

/**
 * @param listener - Called with the mail each time a source is kept for one.
 * @returns The unsubscription.
 */
export function onSourceKept(listener: KeptListener): () => void {
  keptListeners.add(listener);
  return () => {
    keptListeners.delete(listener);
  };
}
