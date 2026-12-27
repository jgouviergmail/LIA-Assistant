/**
 * The steps of the guided tour: ONE table.
 *
 * Everything that counts the steps, names them or walks them reads it: the
 * progress bars, the rank shown, the first step's programme, the arrows. A step
 * says what it needs to be true, and a step that describes something this
 * instance does not offer is not in what the table gives (ADR-280: a capability
 * switched off is offered nowhere) — so no sentence of the tour writes a number
 * of steps.
 */
import type { User } from '@/lib/auth';
import { capabilityEnabled } from '@/lib/capability-state';
import type { AppConfig } from '@/types/app-config';

/** Understand how LIA works, make it yours, start. */
export const TOUR_ACTS = ['understand', 'personalise', 'start'] as const;

export type TourAct = (typeof TOUR_ACTS)[number];

export const TOUR_STEP_IDS = [
  'welcome',
  'loop',
  'memory',
  'signal',
  'tone',
  'look',
  'plan',
  'start',
] as const;

export type TourStepId = (typeof TOUR_STEP_IDS)[number];

/** What the tour knows of the instance and of the account to decide what it shows. */
export interface TourOffer {
  /** The instance's answer (`useAppConfig`); null while it has not answered, or failed to. */
  config: AppConfig | null;
  user: User | null;
}

export interface TourStepDefinition {
  id: TourStepId;
  act: TourAct;
  /** Whether what the step describes exists here; a step without one is always offered. */
  offered?: (offer: TourOffer) => boolean;
}

/**
 * The memory has no deployment flag: the operator's switch alone answers, and a
 * configuration that has not answered offers nothing (the rule of
 * `lib/notifications/events.ts` for the interests). An account that switched its
 * own memory off is told nothing about a memory it does not have.
 */
function memoryOffered({ config, user }: TourOffer): boolean {
  return (
    capabilityEnabled(config?.capabilities, 'memory', Boolean(config)) &&
    user?.memory_enabled !== false
  );
}

export const TOUR_STEPS: readonly TourStepDefinition[] = [
  { id: 'welcome', act: 'understand' },
  { id: 'loop', act: 'understand' },
  { id: 'memory', act: 'understand', offered: memoryOffered },
  { id: 'signal', act: 'understand' },
  { id: 'tone', act: 'personalise' },
  { id: 'look', act: 'personalise' },
  { id: 'plan', act: 'start' },
  { id: 'start', act: 'start' },
];

/**
 * @param offer - The instance and the account.
 * @returns The steps this instance offers this account, in the table's order.
 */
export function offeredSteps(offer: TourOffer): readonly TourStepDefinition[] {
  return TOUR_STEPS.filter(step => step.offered === undefined || step.offered(offer));
}

/**
 * Where a reader stands when the step they were on stops being offered (the
 * instance's answer arrives, a switch moves): the offered step before it.
 *
 * @param steps - The offered steps (`offeredSteps`): the first of the table is always among them.
 * @param id - The step asked for.
 * @returns That step when it is offered, else the last offered one the table places before it.
 */
export function nearestOffered(
  steps: readonly TourStepDefinition[],
  id: TourStepId
): TourStepDefinition {
  const asked = TOUR_STEP_IDS.indexOf(id);
  const before = steps.filter(step => TOUR_STEP_IDS.indexOf(step.id) <= asked);
  return before[before.length - 1] ?? steps[0];
}

/**
 * @param steps - Steps, in the table's order (`offeredSteps`).
 * @param act - One act of the tour.
 * @returns The steps of that act among them.
 */
export function stepsOfAct(
  steps: readonly TourStepDefinition[],
  act: TourAct
): readonly TourStepDefinition[] {
  return steps.filter(step => step.act === act);
}
