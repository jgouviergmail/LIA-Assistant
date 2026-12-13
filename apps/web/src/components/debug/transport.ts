/** One ephemeral viewer. All continuation doors check lifetime before inspecting their payload. */
import { z } from '@/lib/zod';
import { apiClient } from '@/lib/api-client';
import { readAnswer } from '@/lib/server-answer';
import { observationRefused } from './access';
import { generateUUID } from '@/lib/utils';
import { ObservationEventSchema, type ObservationEvent, type ObservationScope } from './contract';
import { debugFrames } from './frames';
import { readHistory, type RunHistory } from './history';
import { JevLiveCall } from './jev-live';
import type { JevCallTrace } from '@/types/jev';

const ENDPOINT = '/debug/observations';
const TOKEN_HEADER = 'X-LIA-Debug-Observation';
const CONTROL_TIMEOUT = 10000;
const CLEANUP_TIMEOUT = 1500;
/** No lease may announce a fact larger than this: a reader never buffers more for one frame. */
const MAX_EVENT_BYTES = 1_048_576;
const Reservation = z
  .strictObject({
    id: z.uuid(),
    token: z.string().min(1).max(256),
    conversation_id: z.uuid().nullable(),
    conversation_revision: z.number().int().nonnegative().nullable(),
    lease_ms: z.number().int().min(3000).max(30000),
    renew_ms: z.number().int().min(1000).max(10000),
    // The server's bound on one fact; the reader holds each frame to it.
    event_bytes: z.number().int().positive().max(MAX_EVENT_BYTES),
  })
  .refine(value => value.renew_ms * 2 < value.lease_ms);
type Reservation = z.infer<typeof Reservation>;
export type ObservationNotice =
  | { type: 'event'; event: ObservationEvent }
  | { type: 'jev'; call: JevCallTrace; bytes: number }
  | { type: 'gap'; count: number }
  | { type: 'status'; status: 'observing' | 'unavailable'; revoked?: boolean };

export interface ObservationSession {
  stop(): void;
  done: Promise<void>;
  readRun(runId: string, signal: AbortSignal): Promise<RunHistory>;
}
type ObservationTarget = ObservationScope | { kind: 'jev' };

function sameScope(
  scope: ObservationTarget,
  actual: { conversation_id: string | null; conversation_revision: number | null }
): boolean {
  return 'kind' in scope
    ? actual.conversation_id === null && actual.conversation_revision === null
    : actual.conversation_id === scope.conversation_id &&
        actual.conversation_revision === scope.conversation_revision;
}

/** Creation is deferred one microtask so React's discarded StrictMode mount makes no request. */
export function startObservation(
  scope: ObservationTarget,
  notify: (notice: ObservationNotice) => void
): ObservationSession {
  const owner = new Viewer(scope, notify);
  return {
    stop: () => owner.stop(),
    done: owner.run(),
    readRun: (id, signal) => owner.readRun(id, signal),
  };
}

class Viewer {
  private live = true;
  private attached = false;
  private readonly abort = new AbortController();
  private timer: ReturnType<typeof setTimeout> | undefined;
  private reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
  private cancellation: Promise<void> | undefined;
  private renewal: Promise<void> | undefined;
  private lease: Reservation | undefined;
  private sequence = 1;

  constructor(
    private readonly scope: ObservationTarget,
    private readonly notify: (notice: ObservationNotice) => void
  ) {}

  stop(): void {
    if (!this.live) return;
    this.live = false;
    clearTimeout(this.timer);
    this.abort.abort();
    // Cancel owns the pending read, including transports that do not react to fetch's signal.
    this.cancellation = this.reader?.cancel().catch(() => undefined);
  }

  private fail(error?: unknown): void {
    if (!this.live) return;
    const revoked = observationRefused(error);
    this.notify(
      revoked
        ? { type: 'status', status: 'unavailable', revoked }
        : { type: 'status', status: 'unavailable' }
    );
    this.stop();
  }

  private get headers(): Record<string, string> {
    return { [TOKEN_HEADER]: this.lease?.token ?? '' };
  }

  private scheduleRenewal(): void {
    if (!this.lease || !this.live) return;
    this.timer = setTimeout(() => {
      this.renewal = this.renew();
    }, this.lease.renew_ms);
  }

  private async renew(): Promise<void> {
    if (!this.live || !this.lease) return;
    try {
      const result = await apiClient.patch<unknown>(
        `${ENDPOINT}/${this.lease.id}`,
        { sequence: ++this.sequence },
        {
          headers: this.headers,
          signal: this.abort.signal,
          timeout: this.lease.renew_ms,
        }
      );
      if (!this.live) return;
      if (!z.object({ phase: z.literal('active') }).safeParse(result).success)
        throw new Error('Inactive observation');
      this.scheduleRenewal();
    } catch (error) {
      this.fail(error);
    }
  }

  async readRun(runId: string, caller: AbortSignal): Promise<RunHistory> {
    if (!this.live || !this.attached || !this.lease || 'kind' in this.scope)
      throw new Error('Inactive observation');
    const signal = AbortSignal.any([
      this.abort.signal,
      caller,
      AbortSignal.timeout(CONTROL_TIMEOUT),
    ]);
    signal.throwIfAborted();
    try {
      const endpoint = `${ENDPOINT}/${this.lease.id}/runs/${encodeURIComponent(runId)}`;
      const response = await apiClient.getResponse(endpoint, {
        headers: this.headers,
        signal,
        timeout: null,
        cache: 'no-store',
      });
      return await readHistory(response, runId, signal, { method: 'GET', endpoint });
    } catch (error) {
      if (observationRefused(error)) this.fail(error);
      throw error;
    }
  }

  private observationFrame(event: string, data: string): void {
    let value: unknown;
    try {
      value = JSON.parse(data);
    } catch {
      this.notify({ type: 'gap', count: 1 });
      return;
    }
    if (event === 'gap') {
      const gap = z.object({ dropped: z.number().int().nonnegative().safe() }).safeParse(value);
      this.notify({ type: 'gap', count: gap.success ? gap.data.dropped : 1 });
      return;
    }
    if ('kind' in this.scope) {
      const call = JevLiveCall.safeParse(value);
      this.notify(
        call.success
          ? { type: 'jev', call: call.data, bytes: new TextEncoder().encode(data).byteLength }
          : { type: 'gap', count: 1 }
      );
      return;
    }
    const parsed = ObservationEventSchema.safeParse(value);
    if (!parsed.success) {
      this.notify({ type: 'gap', count: 1 });
      return;
    }
    if (!sameScope(this.scope, parsed.data)) return;
    this.notify({ type: 'event', event: parsed.data });
  }

  private frame(event: string, data: string): void {
    if (!this.live || !this.lease) return;
    if (event === 'attached') {
      if (this.attached) throw new Error('Observation attached twice');
      this.attached = true;
      clearTimeout(this.timer);
      this.notify({ type: 'status', status: 'observing' });
      this.scheduleRenewal();
      return;
    }
    if (event === 'unavailable') throw new Error('Observation unavailable');
    if (event !== ('kind' in this.scope ? 'jev_call' : 'observation') && event !== 'gap') return;
    if (!this.attached) throw new Error('Unattached observation');
    this.observationFrame(event, data);
  }

  async run(): Promise<void> {
    await Promise.resolve();
    if (!this.live) return;
    try {
      const reservation = await apiClient.post<unknown>(
        ENDPOINT,
        { ...this.scope, operation_id: generateUUID() },
        {
          signal: this.abort.signal,
          timeout: CONTROL_TIMEOUT,
        }
      );
      if (!this.live) return;
      this.lease = readAnswer(Reservation, reservation, { method: 'POST', endpoint: ENDPOINT });
      if (!sameScope(this.scope, this.lease)) throw new Error('Observation scope mismatch');
      this.timer = setTimeout(() => this.fail(), CONTROL_TIMEOUT);
      const response = await apiClient.getResponse(`${ENDPOINT}/${this.lease.id}/events`, {
        headers: this.headers,
        signal: this.abort.signal,
        timeout: null,
        cache: 'no-store',
      });
      if (!this.live) {
        await response.body?.cancel();
        return;
      }
      if (!response.body) throw new Error('Missing observation stream');
      this.reader = response.body.getReader();
      const lease = this.lease;
      for await (const frame of debugFrames(this.reader, () => this.live, lease.event_bytes))
        this.frame(frame.event, frame.data);
      this.fail();
    } catch (error) {
      this.fail(error);
    } finally {
      this.stop();
      await this.cancellation;
      await this.renewal;
      this.reader?.releaseLock();
      if (this.lease) {
        try {
          await apiClient.delete(`${ENDPOINT}/${this.lease.id}`, {
            headers: this.headers,
            timeout: CLEANUP_TIMEOUT,
          });
        } catch {
          /* The lease is the server's fallback when the final close cannot reach it. */
        }
      }
    }
  }
}
