import { z } from '@/lib/zod';
const json = z.json();
export type SmsJson = z.infer<typeof json>;
export const smsOperationSchema = z.enum([
  'sms_token.create',
  'sms_token.revoke',
  'sms_preferences.update',
  'sms_sender_block.update',
  'sms_messages.delete',
]);
export type SmsOperation = z.infer<typeof smsOperationSchema>;
export const smsProposalSchema = z
  .object({
    command_id: z.string().uuid(),
    operation_id: smsOperationSchema,
    content_digest: z.string().regex(/^[0-9a-f]{64}$/),
    before: z.record(z.string(), json),
    after: z.record(z.string(), json),
    expires_at: z.string().datetime({ offset: true }),
  })
  .strict();
export type SmsProposal = z.infer<typeof smsProposalSchema>;
/** A visible message click may only confirm that one immutable source row. */
export const smsSingleEraseProposalSchema = smsProposalSchema.extend({
  operation_id: z.literal('sms_messages.delete'),
  before: z.object({
    sms_messages_to_delete: z.object({
      count: z.number().int().min(0).max(1),
      all_messages: z.literal(false),
      sender_id: z.null(),
      from_ts: z.null(),
      to_ts: z.null(),
      message_ids: z.tuple([z.string().uuid()]),
    }),
  }),
});
export const smsCompletionSchema = z.object({
  outcome: z.object({
    success: z.literal(true),
    committed: z.literal(true),
    phase: z.literal('committed'),
  }),
  secret: z.object({ token: z.string().startsWith('pi_') }).nullable(),
});
/** Two switches: the SMS's notifications are channels of the notification grid (ADR-406). */
export const smsPreferencesSchema = z
  .object({
    ingestion_enabled: z.boolean(),
    assistant_enabled: z.boolean(),
  })
  .strict();
export type SmsPreferences = z.infer<typeof smsPreferencesSchema>;
export interface SmsSettings {
  preferences: SmsPreferences;
  usage: {
    message_count: number;
    receipt_count: number;
    logical_bytes: number;
    max_logical_bytes: number;
    max_receipts: number;
    last_received_at: string | null;
  };
  device_deliveries: Record<
    'pending' | 'sending' | 'sent' | 'failed' | 'unknown' | 'cancelled',
    number
  >;
  /** The SMS sent from LIA; absent from a server that counts no sending. */
  sent?: SmsSentCounts;
}
/** The SMS sent from LIA the archive holds, each as the page shows it (ADR-394). */
export interface SmsSentCounts {
  total: number;
  /** Handed to the iPhone: LIA never sees it leave the phone. */
  emailed: number;
  failed: number;
  /** May have left: never sent twice by itself. */
  unknown: number;
  in_progress: number;
}
export interface IngestionToken {
  id: string;
  source_id: string;
  resource: 'sms';
  label: string | null;
  token_prefix: string;
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}
export interface SmsTokenPage {
  tokens: IngestionToken[];
  total: number;
  as_of: string;
  next_cursor: string | null;
}
export interface SmsBlockPage {
  blocks: { id: string; sender: string; created_at: string }[];
  total: number;
  as_of: string;
  next_cursor: string | null;
}
/** Where a sent SMS's hand-off to the iPhone stands; none says the SMS left the phone. */
export type SmsOutgoingState = 'queued' | 'sending' | 'emailed' | 'failed' | 'unknown';
/** Who sent it: the person's own hand, or the assistant's confirmed card. */
export type SmsAuthor = 'person' | 'assistant';
export interface SmsMessage {
  id: string;
  /** `in`: received; `out`: sent from LIA — `sender` then names the recipient. */
  direction: 'in' | 'out';
  sender: string;
  display_name: string;
  identity_source: 'contact' | 'relation' | 'raw';
  identity_state: string;
  relation_key: string | null;
  body: string;
  received_at: string;
  date_kind: string;
  origin: string;
  /** A sent SMS's hand-off as it reads now; null for a received one. */
  state: SmsOutgoingState | null;
  author: SmsAuthor | null;
  /** The received SMS this one answers. */
  in_reply_to_id: string | null;
  /** Why its hand-off failed, when it did. */
  error_code: string | null;
}
/**
 * An SMS as every surface draws it — a relationship's section reads no hand-off; a page of the
 * archive also says where a sent one stands.
 */
export type SmsLine = Pick<
  SmsMessage,
  | 'id'
  | 'direction'
  | 'sender'
  | 'display_name'
  | 'identity_source'
  | 'identity_state'
  | 'relation_key'
  | 'body'
  | 'received_at'
  | 'date_kind'
  | 'origin'
> &
  Partial<Pick<SmsMessage, 'state' | 'author' | 'in_reply_to_id' | 'error_code'>>;
export interface SmsPage {
  items: SmsMessage[];
  total: number;
  as_of: string;
  revision: number;
  next_cursor: string | null;
}
export interface SmsSender {
  id: string;
  sender: string;
  display_name: string;
  identity_source: 'contact' | 'relation' | 'raw';
  identity_state: string;
  relation_key: string | null;
  total: number;
  latest_at: string;
  /** The spellings this person's SMS arrived under (blocking stays per spelling). */
  senders: string[];
  /** Whether the latest exchange was received or sent. */
  latest_direction: 'in' | 'out';
  /** False past the bound of resolved senders: threads are then spellings, not people. */
  grouped: boolean;
}
export interface SmsSenderPage {
  items: SmsSender[];
  total: number;
  as_of: string;
  revision: number;
  next_cursor: string | null;
}
/** How the archive groups what it lists: the days, newest first, or the senders. */
export type SmsArchiveMode = 'day' | 'sender';

export interface SmsQuery {
  query?: string;
  sender_id?: string;
  from_ts?: string;
  to_ts?: string;
  limit?: number;
  cursor?: string;
}

/** Native display mode is explicitly selected; legacy readers stay lexical. */
export interface SmsDisplayOrder {
  sort: 'recent' | 'oldest' | 'name';
}

/** The sending fold of Settings › SMS (`GET /sms/sending`), read live. */
export interface SmsSendingStatus {
  offered: boolean;
  enabled: boolean;
  /** LIA may read the person's SMS (their assistant consent): « Suggest a reply » reads the thread. */
  assistant_reads: boolean;
  connector: 'ready' | 'none' | 'no_address';
  provider: 'google' | 'microsoft' | 'apple' | null;
  address: string | null;
  destination_changed: boolean;
  has_code: boolean;
  sent_today: number;
  failed_today: number;
  uncertain_today: number;
  region: string | null;
  /** Where the commands go: the address the person proved, else the sender's own. */
  destination: string | null;
  /** The person chose that address, and proved it theirs. */
  destination_custom: boolean;
  /** An address being proven, while the code sent to it is valid. */
  destination_pending: string | null;
  /** When that code stops being valid. */
  destination_pending_until: string | null;
  /** Digits in the code proving it. */
  destination_code_length: number;
  /** The published bounds of one submission. */
  max_recipients: number;
  max_body_chars: number;
  /** The shortest name a recipient search asks about. */
  recipient_query_min_chars: number;
}
export interface SmsSendRequest {
  recipients: string[];
  body: string;
  in_reply_to?: string;
  idempotency_key: string;
}
export interface SmsRecipientOutcome {
  message_id: string;
  line: string;
  state: SmsOutgoingState;
  error_code: string | null;
}
export interface SmsSendResult {
  submission_id: string;
  outcomes: SmsRecipientOutcome[];
}
/** What a number is, as the server reads it. */
export type SmsLineKind =
  | 'mobile'
  | 'mobile_or_fixed'
  | 'fixed'
  | 'voip'
  | 'premium_rate'
  | 'shared_cost'
  | 'toll_free'
  | 'other'
  | 'invalid';
export interface SmsRecipientSuggestions {
  query: string;
  suggestions: { name: string; line: string }[];
  typed: { line: string | null; kind: SmsLineKind; region: string | null } | null;
  truncated: boolean;
}
