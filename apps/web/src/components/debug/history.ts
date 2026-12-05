/** Bounded, content-free durable facts. The server, not the browser, owns counts and prices. */
import { z } from '@/lib/zod';
import { STORED_MAX_BYTES } from './state';

const Scalar = z.union([z.string().max(4096), z.number().finite(), z.boolean(), z.null()]);
const Row = z.record(z.string().max(128), Scalar).refine(row => Object.keys(row).length <= 64);
const Section = z
  .strictObject({
    total: z.number().int().nonnegative().safe(),
    rows: z.array(Row).max(100),
    truncated: z.boolean(),
  })
  .refine(
    value => value.total >= value.rows.length && value.truncated === value.total > value.rows.length
  );
export const RunHistorySchema = z.strictObject({
  schema_version: z.literal(1),
  run_id: z.string().min(1).max(128),
  read_at: z.iso.datetime({ offset: true }),
  billing: Row.nullable(),
  invocations: Section,
  calls: Section,
  decisions: Section,
  actions: Section,
  consultations: Section,
});
export type RunHistory = z.infer<typeof RunHistorySchema>;

/** Abort owns a pending body read too, including a transport that ignores fetch cancellation. */
export async function readHistory(
  response: Response,
  runId: string,
  signal: AbortSignal
): Promise<RunHistory> {
  if (signal.aborted) {
    await response.body?.cancel();
    signal.throwIfAborted();
  }
  if (!response.body) throw new Error('Missing history body');
  const reader = response.body.getReader();
  let cancellation: Promise<void> | undefined;
  const cancel = () => {
    cancellation = reader.cancel().catch(() => undefined);
  };
  signal.addEventListener('abort', cancel, { once: true });
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let bytes = 0;
  let text = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      signal.throwIfAborted();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > STORED_MAX_BYTES) throw new Error('History exceeds its bound');
      text += decoder.decode(value, { stream: true });
    }
    signal.throwIfAborted();
    const result = RunHistorySchema.parse(JSON.parse(text + decoder.decode()));
    if (result.run_id !== runId) throw new Error('History scope mismatch');
    return result;
  } finally {
    signal.removeEventListener('abort', cancel);
    await (cancellation ?? reader.cancel().catch(() => undefined));
    reader.releaseLock();
  }
}
