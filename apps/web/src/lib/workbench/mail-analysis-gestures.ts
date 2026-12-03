/**
 * What a proposal of the inbox analysis opens (ADR-369): one of the Tools' own forms, through
 * its own handoff, prefilled with what the mail brings — never an act by itself. The person
 * reads the form, completes it and saves it, or not; a click writes nothing.
 *
 * - A creation opens on what the analysis read (`MailItem`): an appointment on its day, its
 *   time left to the form's default when the mail gives none — the form then marks the time to
 *   review —; a task due on its day; a reminder once on its day. Its description is what to
 *   remember of the mail, never a link: the mail is the record's SOURCE, kept when the form is
 *   saved (`record-sources`, owner 2026-11-25). An appointment the mail names a person for, and
 *   no place, names that person, so that their address in the address book may fill the place
 *   (`placeOfAddresses`). It invites who wrote the mail (owner 2026-11-25): the sender's
 *   address is the form's first guest, the person free to remove it before saving — never the
 *   reader themselves, nor a mailbox that says it reads no answer.
 * - A change opens the listed record where it lives: the event on its day in its calendar, the
 *   task in its list, the reminders among the reminders — the mail offered as the source of the
 *   change the person may save there. Nothing is changed or deleted until the person does it
 *   there.
 * - An answer opens the composer on the mail.
 *
 * Pure: the panel reads it (measured 2026-11-24: two mails bringing an appointment and a task
 * offered nothing to click).
 */
import type { Language } from '@/i18n/settings';
import { emptyRecurrence } from '@/lib/recurrence';
import type { RecurrenceSpec } from '@/types/recurrence';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import type {
  MailAnalysisRow,
  MailItem,
  MailProposal,
  MailRecordTarget,
} from '@/types/mail-analysis';

import type { ProposedEvent } from './assist';
import type { ApplicationHandoff } from './handoff';
import type { MailSourceRef, RecordRef } from './record-sources';
import { hitHref, toolHref } from './search';
import { sectionPath } from './section-paths';

/** What one proposal does when it is clicked. */
export type ProposalGesture =
  | { kind: 'reply' }
  /** `person`: whose postal address may fill the place the mail leaves empty, or null. */
  | { kind: 'create'; handoff: ApplicationHandoff; person: string | null }
  /** `record` and `source`: the change the person may save there comes from this mail. */
  | { kind: 'open'; href: string; record: RecordRef; source: MailSourceRef };

/** What a gesture is built in: the reader's language. */
export interface GestureFrame {
  lng: Language;
}

/** The mail a row is: the source of whatever its proposals make or change. */
function sourceOf(row: MailAnalysisRow): MailSourceRef {
  return { message_id: row.message_id };
}

/** A day written first in a record's time (`2026-11-26 14:00–15:00`). */
const LEADING_DAY = /^\d{4}-\d{2}-\d{2}/;

/** `HH:MM` of a time the API writes `HH:MM:SS`, or of a naive start `YYYY-MM-DDTHH:MM:SS`. */
function minutesOf(value: string | null): string | null {
  const match = value?.match(/(\d{2}):(\d{2})(?::\d{2})?$/);
  return match ? `${match[1]}:${match[2]}` : null;
}

/** The day and the time an appointment opens on: the item's, else the row's own appointment. */
function startOf(
  row: MailAnalysisRow,
  item: MailItem | null
): { day: string | null; time: string | null } {
  if (item) return { day: item.day, time: item.day ? minutesOf(item.at) : null };
  const day = row.event_on ?? row.event_start?.slice(0, 10) ?? null;
  return { day, time: row.event_start ? minutesOf(row.event_start) : null };
}

/**
 * How a mailbox says, in its own address, that it reads no answer — as whole words of the
 * part before the `@`, in the six languages LIA speaks (`no-reply`, `do_not_reply`,
 * `ne-pas-repondre`…). An invitation sent there would go nowhere.
 */
const READS_NO_ANSWER: readonly string[] = [
  'no reply',
  'do not reply',
  'ne pas repondre',
  'nicht antworten',
  'no responder',
  'non rispondere',
];

/** Whether an address is such a mailbox: by whole words, « bruno.reply » is a person. */
function readsNoAnswer(address: string): boolean {
  const local = address.slice(0, address.lastIndexOf('@')).toLowerCase();
  const words = ` ${local.split(/[._+-]+/).join(' ')} `;
  return READS_NO_ANSWER.some(
    marker => words.includes(` ${marker} `) || words.includes(` ${marker.replace(/ /g, '')} `)
  );
}

/** Whom an appointment made from a mail invites: who wrote it, by their address. */
function guestsOf(row: MailAnalysisRow): string[] {
  const address = row.sender_address.trim();
  if (!address || row.sender_kind === 'reader' || readsNoAnswer(address)) return [];
  return [address];
}

function eventCreation(row: MailAnalysisRow, item: MailItem | null) {
  const summary = item?.title || row.subject;
  const { day, time } = startOf(row, item);
  const place = item?.place ?? '';
  const proposal: ProposedEvent = {
    summary,
    start_date: day,
    start_time: time,
    // The form's own default length, from the start it opens on.
    end_date: null,
    end_time: null,
    all_day: false,
    location: place,
    description: row.summary,
    attendees: guestsOf(row),
    repeat: 'none',
    conference: false,
  };
  const handoff: ApplicationHandoff = {
    kind: 'event',
    summary,
    description: row.summary,
    proposal,
    source: sourceOf(row),
  };
  return { kind: 'create' as const, handoff, person: !place && item?.person ? item.person : null };
}

/** A reminder that rings once, on its day, at its time when the mail gives one. */
function once(item: MailItem | null): RecurrenceSpec | null {
  if (!item?.day) return null;
  const time = minutesOf(item.at);
  const at = time ? [{ hour: Number(time.slice(0, 2)), minute: Number(time.slice(3, 5)) }] : [];
  return { ...emptyRecurrence(item.day), freq: 'once', times: { mode: 'at', at } };
}

function creation(proposal: MailProposal, row: MailAnalysisRow): ProposalGesture | null {
  const item = proposal.item;
  const title = item?.title || row.subject;
  const source = sourceOf(row);
  switch (proposal.kind) {
    case 'event_create':
      return eventCreation(row, item);
    case 'task_create':
      return {
        kind: 'create',
        person: null,
        handoff: { kind: 'task', title, notes: row.summary, due: item?.day ?? null, source },
      };
    case 'reminder_create':
      return {
        kind: 'create',
        person: null,
        handoff: {
          kind: 'reminder',
          reminder: { content: title, recurrence: once(item) },
          source,
        },
      };
    default:
      return null;
  }
}

/** Where a listed record opens: in the tool that holds it. */
function recordHref(record: MailRecordTarget, lng: Language): string {
  if (record.kind === 'event') {
    const day = record.when.match(LEADING_DAY)?.[0] ?? null;
    return hitHref(
      'calendar',
      {
        id: record.target,
        title: record.title,
        subtitle: null,
        mail_folder: null,
        calendar_id: record.container || null,
        day,
        is_folder: false,
      },
      lng
    );
  }
  if (record.kind === 'task') {
    const address = new URLSearchParams({ list: record.container, task: record.target });
    return `${toolHref('tasks', lng)}?${address}`;
  }
  // The analysis is a surface of the Tools: the reminders' page there is offered with it.
  return buildLocalizedPath(sectionPath('reminders'), lng);
}

/**
 * @param proposal - What the analysis proposes, as the API returned it.
 * @param row - The mail it is proposed for.
 * @param frame - The reader's language.
 * @returns What a click opens; null for a proposal that names nothing it could open.
 */
export function proposalGesture(
  proposal: MailProposal,
  row: MailAnalysisRow,
  frame: GestureFrame
): ProposalGesture | null {
  if (proposal.kind === 'reply') return { kind: 'reply' };
  if (proposal.kind.endsWith('_create')) return creation(proposal, row);
  const record = proposal.record;
  if (!record) return null;
  return {
    kind: 'open',
    href: recordHref(record, frame.lng),
    record: { kind: record.kind, container: record.container, id: record.target },
    source: sourceOf(row),
  };
}

/** A contact's postal address, as a place an event holds: its first one, on one line. */
export function placeOfAddresses(
  addresses: readonly { formatted: string; type: string | null }[]
): string | null {
  const lines = (addresses[0]?.formatted ?? '')
    .split('\n')
    .map(line => line.trim())
    .filter(Boolean);
  return lines.length > 0 ? lines.join(', ') : null;
}
