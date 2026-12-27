/**
 * What the tour's tests share: the instance's own answer with one capability
 * changed, an account, and a step that is only its title.
 *
 * A fixture mirrors what the server sends: the configuration starts from the
 * hermetic journeys' own (`e2e/fixtures/app-config.ts`), and a capability's
 * family is the registry's (`domains/feature_switches/registry.py`).
 */
import type { ReactElement, ReactNode } from 'react';
import { vi } from 'vitest';

import { TooltipProvider } from '@/components/ui/tooltip';
import type { User } from '@/lib/auth';
import type { AppConfig } from '@/types/app-config';

import { appConfig } from '../../../../e2e/fixtures/app-config';
import { makeTestUser } from '../../../../e2e/fixtures/test-user';
import { TourContext, type TourContextValue } from '../tour-context';
import { offeredSteps, type TourStepId } from '../tour-steps';

const FAMILIES = {
  memory: 'knowledge',
  interests: 'knowledge',
  heartbeat: 'work',
  workbench: 'work',
} as const;

export type KitCapability = keyof typeof FAMILIES;

/** `/config` as the server answers it, every capability of the tour on unless stated. */
export function configWith(states: Partial<Record<KitCapability, boolean>> = {}): AppConfig {
  const effective: Record<KitCapability, boolean> = {
    memory: true,
    interests: true,
    heartbeat: true,
    workbench: true,
    ...states,
  };
  return {
    ...appConfig,
    features: {
      ...appConfig.features,
      heartbeat_enabled: true,
      workbench_enabled: true,
      home_address_enabled: true,
    },
    capabilities: Object.fromEntries(
      (Object.keys(effective) as KitCapability[]).map(key => [
        key,
        { enabled: effective[key], family: FAMILIES[key] },
      ])
    ),
  };
}

/** A new account, as the server creates one: nothing chosen, costs not displayed. */
export function newcomer(overrides: Partial<User> = {}): User {
  return {
    ...makeTestUser({
      full_name: 'Alex Martin',
      language: 'fr',
      onboarding_completed: false,
      tokens_display_enabled: false,
    }),
    ...overrides,
  };
}

/** What a step is given to stand in, when it is drawn without the dialogue around it. */
export interface TourSetting {
  /** The effective state of some capabilities; the others are on. */
  capabilities?: Partial<Record<KitCapability, boolean>>;
  /** What differs from a new account. */
  user?: Partial<User>;
  /** What differs in what the dialogue hands down (a narrow frame, a spy on `leave`…). */
  tour?: Partial<TourContextValue>;
}

/** The tour's own context, built as the dialogue builds it, around one step. */
export function tourValue({ capabilities, user, tour }: TourSetting = {}): TourContextValue {
  const offer = { config: configWith(capabilities), user: newcomer(user) };
  return {
    lng: 'fr',
    offer,
    steps: offeredSteps(offer),
    narrow: false,
    busy: false,
    // The group idle: a press runs its act, as the real factory does when nothing is in flight.
    press: (_id, act) => ({
      isLoading: false,
      'aria-disabled': undefined,
      onClick: () => void act(),
    }),
    leave: vi.fn(async () => true),
    starter: 'capabilities',
    setStarter: vi.fn(),
    ...tour,
  };
}

/** A wrapper for `render`: the step stands in the tour described. */
export function inTour(setting: TourSetting = {}) {
  const value = tourValue(setting);
  return function TourSettingWrapper({ children }: { children: ReactNode }) {
    return (
      // The application mounts one at its root; a chip of the chat asks for it.
      <TooltipProvider delayDuration={0}>
        <TourContext.Provider value={value}>{children}</TourContext.Provider>
      </TooltipProvider>
    );
  };
}

/** A step reduced to what the dialogue asks of it: a title that can take the focus. */
export function stepStub(id: TourStepId): () => ReactElement {
  return function StepStub() {
    return <h2 tabIndex={-1}>{`onboarding.${id}.title`}</h2>;
  };
}
