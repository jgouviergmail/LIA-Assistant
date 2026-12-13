/**
 * The inbox analysis' API vocabulary (`domains/mail_analysis/schemas.py`): the panel above the
 * Tools' mailbox, its rows as judged at the reading, and what a person changes.
 *
 * Nothing here is a translated sentence: the screen words every state from its own keys.
 */

/** The categories, in the order the panel shows them, the most pressing first. */
export const MAIL_CATEGORIES = [
  'urgent',
  'action',
  'important',
  'information',
  'billing',
  'noise',
] as const;

export type MailCategory = (typeof MAIL_CATEGORIES)[number];
export type MailNature = 'action' | 'billing' | 'information' | 'noise';
export type MailPriority = 'urgent' | 'important' | 'normal';
export type MailNeed = 'reply' | 'event' | 'task' | 'reminder';
export type MailProposalKind =
  | 'reply'
  | 'event_create'
  | 'task_create'
  | 'reminder_create'
  | 'event_update'
  | 'event_delete'
  | 'task_update'
  | 'task_delete'
  | 'reminder_update'
  | 'reminder_delete';
export type MailAnalysisStatus = 'pending' | 'sorted' | 'ready' | 'failed';
export type MailSenderKind = 'contact' | 'name_only' | 'reader' | 'unknown';
export type MailRecordKind = 'event' | 'task' | 'reminder';
export type MailboxState = 'connected' | 'none' | 'unavailable';

/** A record of the reader's a gesture opens, or an event in an appointment's way. */
export interface MailRecordTarget {
  kind: MailRecordKind;
  target: string;
  container: string;
  title: string;
  when: string;
}

/**
 * One thing a mail brings to the reader's calendar or lists, whatever its category: an
 * appointment with or without a time, something to do, something to remember.
 */
export interface MailItem {
  kind: Exclude<MailNeed, 'reply'>;
  title: string;
  /** Its day (`YYYY-MM-DD`), when the mail gives one. */
  day: string | null;
  /** Its time on the reader's wall (`HH:MM:SS`), on its day, when the mail gives one. */
  at: string | null;
  /** Where, as the mail writes it; empty when it names no place. */
  place: string;
  /** Who it is with or at, as the mail names them; empty when it names no one. */
  person: string;
}

export interface MailProposal {
  kind: MailProposalKind;
  record: MailRecordTarget | null;
  /** What a creation makes of what the mail brings, when the analysis described it. */
  item: MailItem | null;
}

/** The money a mail states, as it writes it; a field it does not state is empty. */
export interface MailBill {
  merchant: string;
  subject: string;
  direction: 'debit' | 'credit' | null;
  amount: string;
  currency: string;
  recurrence: 'one_off' | 'weekly' | 'monthly' | 'quarterly' | 'yearly' | null;
  payment: 'by_hand' | 'automatic' | 'paid' | null;
}

/**
 * The person's own label a mail belongs under, as the analysis proposes it (owner request
 * 2026-12-12): Gmail puts a label on the mail; the others move it into a folder. Applied only
 * by the person's gesture, through the Tools' door.
 */
export interface MailLabel {
  kind: 'label' | 'folder';
  /** What the Tools' door takes: a Gmail label's id, a folder's path. */
  ref: string;
  /** The person's own spelling. */
  name: string;
}

export interface MailAnalysisRow {
  id: string;
  message_id: string;
  thread_id: string | null;
  received_at: string;
  sender_name: string;
  sender_address: string;
  subject: string;
  status: MailAnalysisStatus;
  category: MailCategory | null;
  corrected: boolean;
  nature: MailNature | null;
  priority: MailPriority | null;
  deadline_on: string | null;
  event_start: string | null;
  /** The appointment's day, with or without a time. */
  event_on: string | null;
  event_was_at: string | null;
  event_was_on: string | null;
  summary: string;
  briefed: boolean;
  needs: MailNeed[];
  /** What the mail brings to the reader's calendar and lists, whatever its category. */
  items: MailItem[];
  proposals: MailProposal[];
  bill: MailBill | null;
  in_the_way: MailRecordTarget[];
  sender_kind: MailSenderKind;
  sender_contact_name: string;
  answered_at: string | null;
  error_code: string | null;
  /** The person's own label it belongs under, the panel's gesture; none. */
  label: MailLabel | null;
}

/**
 * A category the person gave a sender: every mail of theirs, present and to come, takes it —
 * and a sender called unneeded is no longer analysed.
 */
export interface MailAnalysisRule {
  id: string;
  sender_address: string;
  category: MailCategory;
  created_at: string;
}

/** What every visible row amounts to, exact: the parts add up to the total. */
export interface MailAnalysisCounts {
  by_category: Record<MailCategory, number>;
  pending: number;
  failed: number;
  unjudged: number;
  total: number;
}

export interface MailAnalysisReadState {
  synced_at: string | null;
  requested_at: string | null;
  failures: number;
  error_code: string | null;
  more_to_read: boolean;
}

export interface MailAnalysisToday {
  mails: number;
  cost_eur: number;
}

/** One listed mail, as the panel shows it (`GET /mail-analysis/marks`). */
export interface MailAnalysisMark {
  message_id: string;
  /** The person's category, else the analysis'; null while it is being analysed. */
  category: MailCategory | null;
}

/** What the analysis says of the mails a list shows: its sort chip reads it where it covers. */
export interface MailAnalysisMarks {
  /** The analysis is on and reads this mailbox: its categories are authoritative for the list. */
  covers: boolean;
  items: MailAnalysisMark[];
}

export interface MailAnalysisPanel {
  available: boolean;
  enabled: boolean;
  since_on: string | null;
  whole_inbox: boolean;
  attachment_text_enabled: boolean;
  paused: boolean;
  /** The person stopped the analysis: mails wait until they resume it. */
  stopped: boolean;
  mailbox: MailboxState;
  read: MailAnalysisReadState;
  today: MailAnalysisToday;
  /** Shown rows whose analysis is under way: a first one, or another one asked. */
  under_way: number;
  counts: MailAnalysisCounts;
  rows: MailAnalysisRow[];
  matching: number;
  limit: number;
  offset: number;
  tracked_max: number;
}

export interface MailAnalysisWholeInbox {
  /** The inbox's mails the rows do not know yet. */
  mails: number;
  complete: boolean;
  cost_eur: number | null;
  /** The mails analysed already that a complete re-analysis would sort again. */
  analysed: number;
  again_cost_eur: number | null;
  tracked_max: number;
}

/** How an act of the analysis went: done, or refused with what the API said. */
export type MailAnalysisAct = { done: true } | { done: false; error: unknown };

export interface MailAnalysisSettingsUpdate {
  enabled?: boolean;
  attachment_text_enabled?: boolean;
}

/**
 * The person's own switches of the analysis, as the settings show them
 * (`GET /mail-analysis/settings`): the panel's dialog's switches, read without opening the
 * mailbox (L10c, one form behind two doors).
 */
export interface MailAnalysisSettings {
  /** The instance offers the analysis now (its ceiling and the operator's switch). */
  available: boolean;
  /** The person turned it on; never asked is off. */
  enabled: boolean;
  /** The beginning of a mail's first document is read with it. */
  attachment_text_enabled: boolean;
}
