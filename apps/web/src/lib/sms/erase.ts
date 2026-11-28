/**
 * Erasing ONE SMS (ADR-357): the command proposed for that message alone, its scope checked
 * (that one immutable message, not expired), then confirmed through the same server command
 * writer as every erasure. The page's trash and a received SMS's notice share it (Task 12); the
 * service worker spells the same two steps in its own file (it cannot import the app).
 */
import { smsCompletionSchema, smsSingleEraseProposalSchema, type SmsJson } from '@/types/sms';

/** POST through the caller's client: the endpoint and its JSON body. */
export type SmsPost = (endpoint: string, body: Record<string, SmsJson>) => Promise<unknown>;

/**
 * How an erasure ended: done; refused before anything was confirmed; abandoned because the
 * caller no longer stands (an account switch); or uncertain — the confirmation may have landed.
 */
export type SmsEraseOutcome = 'erased' | 'refused' | 'abandoned' | 'uncertain';

export interface SmsEraseOptions {
  /** The clock a proposal's expiry is read on. */
  now?: () => number;
  /** Whether the caller still stands once the proposal came back. */
  stillCurrent?: () => boolean;
}

/**
 * @param post - The caller's POST.
 * @param messageId - The one message to erase.
 * @param options - The clock and the caller's standing.
 * @returns How it ended; never throws.
 */
export async function eraseOneSms(
  post: SmsPost,
  messageId: string,
  { now = Date.now, stillCurrent = () => true }: SmsEraseOptions = {}
): Promise<SmsEraseOutcome> {
  let proposal;
  try {
    proposal = smsSingleEraseProposalSchema.parse(
      await post('/sms/commands', {
        operation_id: 'sms_messages.delete',
        payload: { message_ids: [messageId] },
      })
    );
  } catch {
    return 'refused';
  }
  if (!stillCurrent()) return 'abandoned';
  if (
    proposal.before.sms_messages_to_delete.message_ids[0] !== messageId ||
    Date.parse(proposal.expires_at) <= now()
  )
    return 'refused';
  try {
    smsCompletionSchema.parse(
      await post(`/sms/commands/${proposal.command_id}/confirm`, {
        content_digest: proposal.content_digest,
      })
    );
    return 'erased';
  } catch {
    return 'uncertain';
  }
}
