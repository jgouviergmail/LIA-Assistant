/** One browser gesture outlives the component that asked. Only an explicit run may POST. */
import type {
  MediaAIMetadata,
  MediaAIReceipt,
  MediaAIResults,
  MediaOperation,
} from '@/types/media-ai';
import { PollLifetime } from './stream-clock';
import { generateUUID } from '@/lib/utils';
import { ApiError } from '@/lib/api-client';
import { identityKey, keepIdentity, readIdentity, searchScope } from './ai-session';

export class MediaAiRequestError extends Error {
  constructor(
    readonly reason: 'pending' | 'unknown' | 'lost' | 'storage' | 'failed',
    readonly code?: string | null
  ) {
    super(`media_ai_${reason}`);
  }
}
interface Reader<K extends MediaOperation> {
  metadata: () => Promise<MediaAIMetadata>;
  read: (id: string) => Promise<MediaAIReceipt<K>>;
}
export interface RequestSnapshot<K extends MediaOperation> {
  receipt: MediaAIReceipt<K> | null;
  busy: boolean;
  error: Error | null;
  pollBudget?: number;
}
type Sender<K extends MediaOperation> = (
  id: string,
  timeout: number
) => Promise<MediaAIReceipt<K> | undefined>;

export class MediaAiRequest<K extends MediaOperation> {
  private value: RequestSnapshot<K> = { receipt: null, busy: false, error: null };
  private listeners = new Set<() => void>();
  private identity: string | null = null;
  private key: string | null = null;
  private aliasKey: string | null = null;
  private restored: Promise<void> | null = null;
  private restorationFinished = false;
  private running: Promise<MediaAIResults[K] | undefined> | null = null;
  private reading: Promise<void> | null = null;
  readonly polling = new PollLifetime();
  readonly body: object;

  constructor(
    private readonly account: string,
    readonly operation: K,
    body: object,
    private readonly reader: Reader<K>
  ) {
    this.body = structuredClone(body);
  }

  snapshot = (): RequestSnapshot<K> => this.value;
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  get disposable(): boolean {
    const unresolved =
      this.identity && (!this.value.receipt || this.value.receipt.state === 'admitted');
    return !unresolved && !this.running && !this.reading && this.listeners.size === 0;
  }

  private publish(change: Partial<RequestSnapshot<K>>): void {
    this.value = { ...this.value, ...change };
    this.listeners.forEach(listener => listener());
  }
  private accept(receipt: MediaAIReceipt<K>): void {
    if (receipt.operation !== this.operation || receipt.request_id !== this.identity) {
      throw new MediaAiRequestError('unknown');
    }
    this.publish({ receipt, error: null });
    this.retain(receipt.state !== 'admitted');
  }

  private retain(settled: boolean, newest = false): void {
    if (!this.identity || !this.key) return;
    try {
      keepIdentity(this.key, this.identity, settled);
      if (this.aliasKey && (newest || readIdentity(this.aliasKey) === this.identity)) {
        keepIdentity(this.aliasKey, this.identity, settled);
      }
    } catch {
      throw new MediaAiRequestError('storage');
    }
  }
  result(): MediaAIResults[K] | undefined {
    const receipt = this.value.receipt;
    if (!receipt?.result) return undefined;
    return {
      ...receipt.result,
      usage: receipt.original_usage,
      replayed: receipt.replayed,
      costKnown: receipt.cost_known,
    };
  }

  restore = (): Promise<void> => {
    this.restored ??= this.restoreOnce().finally(() => {
      this.restorationFinished = true;
    });
    return this.restored;
  };
  private async restoreOnce(): Promise<void> {
    try {
      this.key = await identityKey(this.account, this.operation, this.body);
      if (this.operation === 'search' && 'text' in this.body) {
        this.aliasKey = await identityKey(this.account, this.operation, searchScope(this.body));
      }
      this.identity = readIdentity(this.key);
      if (this.identity) {
        try {
          const metadata = await this.reader.metadata();
          this.publish({ pollBudget: metadata.poll_budget_seconds });
        } catch {
          /* Reading a receipt remains available when new admissions are unavailable. */
        }
        await this.refresh();
      }
    } catch {
      this.publish({
        error: this.identity
          ? new MediaAiRequestError('unknown')
          : new MediaAiRequestError('storage'),
      });
    }
  }

  refresh = (): Promise<void> => {
    if (this.reading) return this.reading;
    this.reading = this.readOnce().finally(() => {
      this.reading = null;
    });
    return this.reading;
  };
  private async readOnce(): Promise<void> {
    if (!this.identity) return;
    this.publish({ busy: true });
    try {
      this.accept(await this.reader.read(this.identity));
    } catch {
      this.publish({ error: new MediaAiRequestError('unknown') });
    } finally {
      this.publish({ busy: false });
    }
  }

  run(send: Sender<K>): Promise<MediaAIResults[K] | undefined> {
    // Reserve BEFORE the first await: two activations in one event loop share this promise.
    this.running ??= this.runOnce(send).finally(() => {
      this.running = null;
    });
    return this.running;
  }

  private async recover(error: unknown, submitted: boolean): Promise<void> {
    // A refused local admission is known unspent. Only a sent act needs a receipt read.
    if (!submitted) this.identity = null;
    if (submitted && this.identity) await this.refresh();
    if (this.value.receipt) return;
    this.publish({
      error:
        error instanceof ApiError || error instanceof MediaAiRequestError
          ? error
          : new MediaAiRequestError('unknown'),
    });
  }
  private async runOnce(send: Sender<K>): Promise<MediaAIResults[K] | undefined> {
    const restoring = !this.restorationFinished;
    await this.restore();
    // A click racing the restoration joins the original act; only a subsequent gesture
    // after its outcome was displayed may begin another one.
    if (restoring && this.identity) return this.result();
    if (this.value.receipt?.state === 'admitted') {
      await this.refresh();
      return this.result();
    }
    this.publish({ busy: true, error: null, receipt: null });
    let submitted = false;
    try {
      if (!this.key) throw new MediaAiRequestError('storage');
      const metadata = await this.reader.metadata();
      const seconds = metadata.timeout_seconds[this.operation];
      if (!Number.isFinite(seconds) || seconds <= 0) throw new MediaAiRequestError('unknown');
      this.identity = generateUUID();
      this.retain(false, true);
      this.polling.clear();
      this.publish({ pollBudget: metadata.poll_budget_seconds });
      submitted = true;
      const answer = await send(this.identity, seconds * 1000);
      if (!answer) throw new MediaAiRequestError('unknown');
      this.accept(answer);
    } catch (error) {
      await this.recover(error, submitted);
    } finally {
      this.publish({ busy: false });
    }
    return this.result();
  }
}
