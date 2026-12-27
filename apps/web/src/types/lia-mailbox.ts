import { z } from '@/lib/zod';

/**
 * LIA's own mailbox (`GET /lia-mailbox`): what the settings read of the Gmail account a
 * person connected for LIA. The API owns the two vocabularies
 * (`domains/lia_mailbox/schemas.py`); `test_web_closed_lists_guard.py` holds these lists
 * to them.
 */
const liaMailboxCountsSchema = z.object({
  received: z.number(),
  // E-mails of the person's LIA replied to: with an answer, or with a question.
  answered: z.number(),
  // Not the person's to answer: moved to the mailbox's trash.
  set_aside: z.number(),
  // Among those set aside: they named the person's address without proving it.
  unproven: z.number(),
});

export const liaMailboxViewSchema = z.object({
  // absent: nothing to reconnect; active: swept and written from; error: to be authorised again.
  state: z.enum(['absent', 'active', 'error']),
  address: z.string().nullable(),
  // Whether the person's own Gmail could be read when the mailbox was connected.
  identity_check: z.enum(['clear', 'unknown']).nullable(),
  // What arrived since the mailbox was connected, counted exactly by the server; none when absent.
  counts: liaMailboxCountsSchema.nullable(),
});

export type LiaMailboxView = z.infer<typeof liaMailboxViewSchema>;
export type LiaMailboxCounts = z.infer<typeof liaMailboxCountsSchema>;

/** The connector type of the mailbox, as the connectors list names it. */
export const LIA_MAILBOX_CONNECTOR_TYPE = 'google_lia_mailbox';
