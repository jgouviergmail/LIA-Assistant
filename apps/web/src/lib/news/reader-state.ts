import type { NewsStateView } from '@/types/news';

export interface NewsReadSnapshot {
  read: boolean;
  busy: boolean;
  failed: boolean;
}

/** Serial CAS writes: manual intent wins acknowledgements already sent by presentation. */
export class NewsReadQueue {
  snapshot: NewsReadSnapshot;
  private actual: boolean;
  private pending: boolean | undefined;
  private automatic = false;
  private manual = false;
  private closed = false;
  private listeners = new Set<() => void>();

  constructor(
    read: boolean,
    private version: number,
    private send: (read: boolean, version: number) => Promise<NewsStateView | undefined>,
    private changed?: () => void
  ) {
    this.actual = read;
    this.snapshot = { read, busy: false, failed: false };
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  async presented(): Promise<void> {
    if (this.automatic || this.manual || this.actual || this.closed) return;
    this.automatic = true;
    await this.request(true);
  }

  async choose(read: boolean): Promise<void> {
    this.manual = true;
    await this.request(read);
  }

  close(): void {
    this.closed = true;
    this.pending = undefined;
  }

  open(): void {
    this.closed = false;
  }

  /** Refresh a server observation, never replay the presentation or overwrite a queued choice. */
  observe(read: boolean, version: number): void {
    if (this.snapshot.busy || version < this.version) return;
    this.actual = read;
    this.version = version;
    if (this.snapshot.read !== read || this.snapshot.failed) {
      this.publish({ read, busy: false, failed: false });
    }
  }

  private publish(snapshot: NewsReadSnapshot): void {
    if (this.closed) return;
    this.snapshot = snapshot;
    this.changed?.();
    this.listeners.forEach(listener => listener());
  }

  private async request(read: boolean): Promise<void> {
    if (this.closed) return;
    this.pending = read;
    if (this.snapshot.busy) {
      this.publish({ ...this.snapshot, read });
      return;
    }
    this.publish({ read, busy: true, failed: false });
    while (this.pending !== undefined && !this.closed) {
      const desired = this.pending;
      this.pending = undefined;
      const result = await this.send(desired, this.version);
      if (this.closed) return;
      if (!result) {
        this.pending = undefined;
        this.publish({ read: this.actual, busy: false, failed: true });
        return;
      }
      this.version = result.version;
      this.actual = result.read_revision_id !== null;
    }
    this.publish({ read: this.actual, busy: false, failed: false });
  }
}
