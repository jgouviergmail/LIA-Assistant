import { NOTICE_STREAM } from '@/lib/answer-origins';
import { tryReadAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';

/** The channel's signal for a received SMS (`ChannelSignal.SMS_RECEIVED` on the server). */
export const SMS_RECEIVED = 'sms_received';

const signal = z.object({
  type: z.literal(SMS_RECEIVED),
  user_id: z.string().uuid(),
  message_id: z.string().uuid(),
  occurrence_id: z.string().uuid(),
  // The person's toast choice for a received SMS (ADR-406): a boolean on the live event,
  // a string in push data. Absent (an older server): shown.
  toast: z
    .union([z.boolean(), z.enum(['true', 'false'])])
    .transform(value => value === true || value === 'true')
    .optional(),
});
export type SmsReceivedSignal = z.infer<typeof signal>;
/** Bounded, ephemeral replay suppression for one authenticated account lifetime.
 * Payload text and wire URLs are never projected into the signal.
 */
export class SmsSignalInbox {
  private readonly seen = new Set<string>();
  constructor(private readonly owner: string | undefined) {}
  accept(payload: unknown): SmsReceivedSignal | null {
    // The live channel and a push carry the same signal: either is said under the channel.
    const read = tryReadAnswer(signal, payload, { ...NOTICE_STREAM, part: SMS_RECEIVED });
    if (!read || !this.owner || read.user_id !== this.owner) return null;
    if (this.seen.has(read.occurrence_id)) return null;
    if (this.seen.size >= 512) {
      const first = this.seen.values().next().value;
      if (first) this.seen.delete(first);
    }
    this.seen.add(read.occurrence_id);
    return read;
  }
}
