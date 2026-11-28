import type { Ambience } from './lia-life';
import type { Season } from './season';

/**
 * LIA's remarks, when a model writes them: what the scene asks for and what it
 * keeps until it is said.
 *
 * A lot is asked for LIA's next stops only, and only when nothing written is left
 * ahead of it. Lines live in memory for the visit; one that was never shown stays
 * until LIA passes that way again. Nothing here calls the network: the scene says
 * what it wants, and whoever owns the request offers the answer back.
 */

/** What the model is told of the scene: three closed words, as the server accepts them. */
export interface RemarkScene {
  time_of_day: 'morning' | 'day' | 'evening' | 'night';
  weather: 'clear' | 'rain' | 'snow' | 'fog';
  season: 'spring' | 'summer' | 'autumn' | 'winter';
}
/** Asks for the written lines of some stops; the answer comes back through `offer`. */
export interface RemarkWriter {
  /** Most stops one lot may cover, as the instance publishes it. */
  lotSize: number;
  ask(places: string[], scene: RemarkScene): void;
}

const TIME_OF_DAY: Record<Ambience['phase'], RemarkScene['time_of_day']> = {
  dawn: 'morning',
  morning: 'morning',
  noon: 'day',
  afternoon: 'day',
  evening: 'evening',
  night: 'night',
  unknown: 'day',
};
export function remarkScene(ambience: Ambience, season: Season): RemarkScene {
  return {
    time_of_day: TIME_OF_DAY[ambience.phase],
    weather: ambience.weather === 'neutral' ? 'clear' : ambience.weather,
    // An undated scene is dressed as summer.
    season: season === 'neutral' ? 'summer' : season,
  };
}

/** After an answer that brought nothing, the scene waits this long before it asks again. */
export const REMARKS_RETRY_SECONDS = 60;
const NONE: ReadonlySet<string> = new Set();

export class WrittenRemarks {
  private readonly lines = new Map<string, string>();
  private asking = false;
  private retryAt = 0;
  private stops: ReadonlySet<string> = NONE;

  /** The stops a written line is ready for. The same set until the lines change. */
  get scripted(): ReadonlySet<string> {
    return this.stops;
  }
  /**
   * The stops to ask a lot for, or null when nothing is to be asked now: a lot is on
   * its way, the last one brought nothing, or a line is still waiting ahead.
   * Every other stop of the plan: a remark needs a silence before it.
   */
  wanted(plan: readonly string[], lotSize: number, time: number): string[] | null {
    if (this.asking || time < this.retryAt || lotSize < 1) return null;
    // Anywhere ahead, not only at the stops a lot would cover: the plan moves on as LIA does.
    if (!plan.length || plan.some(id => this.lines.has(id))) return null;
    this.asking = true;
    return plan.filter((_, index) => index % 2 === 0).slice(0, lotSize);
  }
  /** Take the answer to the lot that was asked; an empty one defers the next request. */
  offer(lines: Readonly<Record<string, string>>, time: number): void {
    this.asking = false;
    const written = Object.entries(lines).filter(([, text]) => text.trim());
    if (!written.length) {
      this.retryAt = time + REMARKS_RETRY_SECONDS;
      return;
    }
    for (const [place, text] of written) this.lines.set(place, text.trim());
    this.stops = new Set(this.lines.keys());
  }
  line(place: string): string | null {
    return this.lines.get(place) ?? null;
  }
  /** The line was shown: it is said once. */
  spoken(place: string): void {
    if (this.lines.delete(place)) this.stops = new Set(this.lines.keys());
  }
}
