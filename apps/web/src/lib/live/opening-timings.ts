/**
 * How long a Live opening made the person wait, stage by stage (latency lot 0).
 *
 * Measured from the start click; each stage keeps the FIRST time it is
 * reached, so a later reconnection never rewrites the opening. The figures
 * travel with the session's end request (`opening`), where the API observes
 * them and logs them: facts only, never shown.
 */

/** The stages of an opening, in the order the person meets them. */
export type LiveOpeningStage = 'minted' | 'media' | 'connected';

/** What `POST /live/sessions/{id}/end` takes under `opening`. */
export interface LiveOpeningReport {
  minted_ms?: number;
  media_ms?: number;
  connected_ms?: number;
}

const FIELD: Record<LiveOpeningStage, keyof LiveOpeningReport> = {
  minted: 'minted_ms',
  media: 'media_ms',
  connected: 'connected_ms',
};

export class OpeningTimings {
  private readonly startedAt: number;
  private readonly reached: LiveOpeningReport = {};

  constructor(private readonly now: () => number = () => Date.now()) {
    this.startedAt = now();
  }

  /** The stage is reached now — unless it was already. */
  mark(stage: LiveOpeningStage): void {
    const field = FIELD[stage];
    if (this.reached[field] !== undefined) return;
    this.reached[field] = Math.max(0, Math.round(this.now() - this.startedAt));
  }

  /** The stages reached, or null when none was. */
  report(): LiveOpeningReport | null {
    return Object.keys(this.reached).length ? { ...this.reached } : null;
  }
}
