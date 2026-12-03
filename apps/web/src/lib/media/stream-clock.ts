/** Source freshness and visible polling are independent, monotonic budgets. */
const POLL_BASE_MS = 1000;
const POLL_BACKOFF_MAX_MS = 10000;
const POLL_JITTER_FRACTION = 0.1;

export interface PollState {
  identity: string;
  budget: VisiblePollBudget;
  attempt: number;
}

/** Own a gesture's polling budget across mounts without exposing a mutable prop to React. */
export class PollLifetime {
  private current: PollState | null = null;

  begin(identity: string, now: number, active: boolean): PollState {
    if (this.current?.identity !== identity) {
      this.current = { identity, budget: new VisiblePollBudget(Infinity, now, active), attempt: 0 };
    }
    return this.current;
  }

  clear(): void {
    this.current = null;
  }
}

export class FreshnessClock {
  private readonly until: number;
  constructor(
    serverNow: string,
    freshUntil: string | null,
    private readonly anchoredAt: number
  ) {
    const remaining = freshUntil === null ? 0 : Date.parse(freshUntil) - Date.parse(serverNow);
    this.until = anchoredAt + (Number.isFinite(remaining) ? Math.max(0, remaining) : 0);
  }
  /** Anchor at request START so transport latency can never extend a source lifetime. */
  fresh(now: number): boolean {
    return now >= this.anchoredAt && now < this.until;
  }
  remaining(now: number): number {
    return this.fresh(now) ? this.until - now : 0;
  }
}

export class VisiblePollBudget {
  private spent = 0;
  private started: number | null;
  private ceiling: number;
  constructor(seconds: number, now: number, visible: boolean) {
    this.ceiling = Math.max(0, seconds) * 1000;
    this.started = visible ? now : null;
  }
  remaining(now: number): number {
    const active = this.started === null ? 0 : Math.max(0, now - this.started);
    return Math.max(0, this.ceiling - this.spent - active);
  }
  visibility(visible: boolean, now: number): void {
    if (this.started !== null) this.spent += Math.max(0, now - this.started);
    this.started = visible ? now : null;
  }
  /** A source reply may tighten a gesture's budget, never replenish it. */
  limit(seconds: number): void {
    this.ceiling = Math.min(this.ceiling, Math.max(0, seconds) * 1000);
  }
}

export function nextPollDelay(retrySeconds: number, attempt: number, random: number): number {
  const backoff = Math.min(
    POLL_BACKOFF_MAX_MS,
    POLL_BASE_MS * 2 ** Math.min(20, Math.max(0, attempt))
  );
  return (
    Math.max(0, retrySeconds * 1000, backoff) +
    backoff * POLL_JITTER_FRACTION * Math.max(0, Math.min(1, random))
  );
}
