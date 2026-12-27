import { z } from '@/lib/zod';

/**
 * The accounts a model lives in (spec 2026-12-22): what the administration reads of them,
 * the journal of their sessions, and what such an account reads of itself.
 *
 * The API owns the three vocabularies (`domains/resident/vocabulary.py`) and every shape
 * (`domains/resident/schemas.py`): `test_web_closed_lists_guard.py` and
 * `test_web_strict_objects_guard.py` hold these to them. An amount travels as decimal text.
 */

// Where a declared account stands. off: its switch is off, or the account itself can no
// longer run (deactivated, deleted, an administrator's); blocked: a ceiling refuses it.
export const residentStateSchema = z.enum(['in_session', 'off', 'paused', 'blocked', 'asleep']);

// Why a session started. clock: the instant the model asked for when it last rested.
export const wakeTriggerSchema = z.enum(['birth', 'clock', 'arrival', 'mail', 'manual']);

export const sessionEndSchema = z.enum([
  'rested',
  'step_cap',
  'no_gesture',
  'quota_blocked',
  'refused',
  'truncated',
  'failed',
  'stopped',
  'abandoned',
]);

export const residentAdminRowSchema = z.strictObject({
  user_id: z.string(),
  email: z.string(),
  full_name: z.string().nullable(),
  enabled: z.boolean(),
  state: residentStateSchema,
  paused_at: z.string().nullable(),
  pause_note: z.string().nullable(),
  next_wake_at: z.string().nullable(),
  // Set when something other than its own rest made the wake due.
  wake_trigger: wakeTriggerSchema.nullable(),
  sessions_today: z.number(),
  last_ending: sessionEndSchema.nullable(),
  last_ended_at: z.string().nullable(),
  cycle_cost_eur: z.string(),
  own_model_cost_eur: z.string(),
});

export const residentAdminListSchema = z.strictObject({
  items: z.array(residentAdminRowSchema),
  total: z.number(),
});

export const residentSessionRowSchema = z.strictObject({
  id: z.string(),
  trigger: wakeTriggerSchema,
  started_at: z.string(),
  // Both null while the session runs.
  ended_at: z.string().nullable(),
  ending: sessionEndSchema.nullable(),
  steps: z.number(),
  turns: z.number(),
  cards: z.number(),
});

export const residentSessionPageSchema = z.strictObject({
  items: z.array(residentSessionRowSchema),
  total: z.number(),
  page: z.number(),
  page_size: z.number(),
});

/** The most the reason of a pause may hold: the server's bound (`test_web_pairing.py`). */
export const RESIDENT_PAUSE_NOTE_MAX_CHARS = 500;

/** What an account is told of itself: whether a model lives in it right now. */
export const residentSelfSchema = z.strictObject({ lived_in: z.boolean() });

const notebookNoteSchema = z.strictObject({ number: z.number(), text: z.string() });

export const notebookPageSchema = z.strictObject({
  notes: z.array(notebookNoteSchema),
  // The characters the notes hold together, and the most the notebook may hold.
  size: z.number(),
  limit: z.number(),
});

export type ResidentState = z.infer<typeof residentStateSchema>;
export type WakeTrigger = z.infer<typeof wakeTriggerSchema>;
export type SessionEnd = z.infer<typeof sessionEndSchema>;
export type ResidentAdminRow = z.infer<typeof residentAdminRowSchema>;
export type ResidentAdminList = z.infer<typeof residentAdminListSchema>;
export type ResidentSessionRow = z.infer<typeof residentSessionRowSchema>;
export type ResidentSessionPage = z.infer<typeof residentSessionPageSchema>;
export type ResidentSelf = z.infer<typeof residentSelfSchema>;
export type NotebookPage = z.infer<typeof notebookPageSchema>;
