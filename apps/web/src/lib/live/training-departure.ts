/** Keep the owning local close reachable across route unmounts; never open or reconnect. */
export class TrainingDeparture {
  private entry: { owner: string; token: symbol; settle: () => Promise<boolean> } | null = null;
  private pending: { token: symbol; task: Promise<boolean> } | null = null;
  private listeners = new Set<() => void>();

  owner = (): string | null => this.entry?.owner ?? null;
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  retain(owner: string, settle: () => Promise<boolean>): () => void {
    if (this.entry) throw new Error('training_live_local_owner_held');
    const token = Symbol();
    this.entry = { owner, token, settle };
    this.publish();
    return () => {
      if (this.entry?.token !== token) return;
      this.entry = null;
      this.publish();
    };
  }

  close(owner: string): Promise<boolean> {
    const entry = this.entry;
    if (!entry) return Promise.resolve(true);
    if (entry.owner !== owner) return Promise.resolve(false);
    if (this.pending?.token === entry.token) return this.pending.task;
    const task = Promise.resolve()
      .then(entry.settle)
      .then(
        joined => {
          if (joined && this.entry?.token === entry.token) {
            this.entry = null;
            this.publish();
          }
          return joined;
        },
        () => false
      );
    this.pending = { token: entry.token, task };
    void task.finally(() => {
      if (this.pending?.task === task) this.pending = null;
    });
    return task;
  }

  private publish(): void {
    for (const listener of this.listeners) listener();
  }
}

export const trainingDeparture = new TrainingDeparture();
