/**
 * The demonstration of a chat turn: its requests, and the rule of a draft.
 *
 * Written in advance. Nothing here is asked of a model, of a provider or of the
 * server: a demonstration costs nothing and answers at once. Its words are the
 * tour's translations (`onboarding.loop.scenarios.<id>.*`).
 */
import {
  CalendarDays,
  CloudSun,
  Mail,
  MapPin,
  Star,
  Sun,
  Utensils,
  type LucideIcon,
} from '@/lib/icons';

/** A request that ends on a draft, then two that only read. */
export const LOOP_SCENARIO_IDS = ['mail', 'day', 'place'] as const;

export type LoopScenarioId = (typeof LOOP_SCENARIO_IDS)[number];

/** What a draft is: waiting for an answer (edited or not), or settled for good. */
export type DraftState = 'waiting' | 'edited' | 'sent' | 'cancelled';

/** The three answers the chat offers on a draft. */
export type DraftAnswer = 'confirm' | 'edit' | 'cancel';

/**
 * @param state - What the draft is.
 * @param answer - What the person answers.
 * @returns What the draft becomes: sent and cancelled are final, an edit leaves it open.
 */
export function answerDraft(state: DraftState, answer: DraftAnswer): DraftState {
  if (state === 'sent' || state === 'cancelled') return state;
  if (answer === 'confirm') return 'sent';
  return answer === 'cancel' ? 'cancelled' : 'edited';
}

/** A source LIA reads while it prepares: the last part of its sentence's key, and its glyph. */
export interface LoopSource {
  key: string;
  icon: LucideIcon;
}

export interface LoopScenario {
  id: LoopScenarioId;
  icon: LucideIcon;
  work: readonly LoopSource[];
  /** The request commits the person: it ends on a draft that waits for an answer. */
  draft: boolean;
  /** What the turn is said to have cost, to an account that displays costs. */
  tokens: number;
  euros: number;
}

export const LOOP_SCENARIOS: Record<LoopScenarioId, LoopScenario> = {
  mail: {
    id: 'mail',
    icon: Mail,
    work: [
      { key: 'work_mail', icon: Mail },
      { key: 'work_agenda', icon: CalendarDays },
    ],
    draft: true,
    tokens: 1842,
    euros: 0.004,
  },
  day: {
    id: 'day',
    icon: Sun,
    work: [
      { key: 'work_agenda', icon: CalendarDays },
      { key: 'work_weather', icon: CloudSun },
      { key: 'work_mail', icon: Mail },
    ],
    draft: false,
    tokens: 1204,
    euros: 0.002,
  },
  place: {
    id: 'place',
    icon: Utensils,
    work: [
      { key: 'work_places', icon: MapPin },
      { key: 'work_reviews', icon: Star },
    ],
    draft: false,
    tokens: 1204,
    euros: 0.002,
  },
};

/** The moments of a scene, by the rank each is reached at. */
export interface LoopMoments {
  /** The request is written. */
  ask: number;
  /** LIA starts to prepare; source `n` is read at `work + 1 + n`. */
  work: number;
  /** What LIA prepared is shown: a draft, or an answer. */
  result: number;
  /** The scene has nothing more to play; a draft then waits for the person. */
  end: number;
  /** The wait before each moment (`useTimeline`). */
  delays: readonly number[];
}

const ASK_MS = 500;
const WORK_MS = 650;
const SOURCE_MS = 420;
const RESULT_MS = 550;
const CLOSING_MS = 450;

/**
 * @param scenario - One request of the demonstration.
 * @returns When each of its moments is reached. A read closes one moment after its answer;
 * a draft's last moment is the draft itself.
 */
export function loopMoments(scenario: LoopScenario): LoopMoments {
  const sources = scenario.work.map(() => SOURCE_MS);
  const delays = [ASK_MS, WORK_MS, ...sources, RESULT_MS, ...(scenario.draft ? [] : [CLOSING_MS])];
  return { ask: 1, work: 2, result: 3 + sources.length, end: delays.length, delays };
}
