/**
 * OnboardingTour — the frame of the guided tour: how it is walked, what it
 * counts, and how it ends.
 *
 * The end is a contract inherited from the dialogue it replaces, and each line
 * of it was a defect once: a way out that did not persist re-opened the tour on
 * every navigation, a navigation that did not wait for the persistence opened
 * it again on arrival, and a busy button that lost the keyboard dropped the
 * person on the page behind.
 *
 * The steps are reduced to their titles here: each has its own tests.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { User } from '@/lib/auth';
import { chatDraftHref } from '@/lib/chat-href';
import type { AppConfig } from '@/types/app-config';

import { arrowTurnsPage, OnboardingTour } from '../OnboardingTour';
import { TOUR_STEPS } from '../tour-steps';
import { configWith, newcomer } from './tour-test-kit';

const world = vi.hoisted(() => ({
  user: null as unknown,
  config: null as unknown,
  configError: null as Error | null,
  patch: vi.fn(),
  push: vi.fn(),
  toastError: vi.fn(),
  // One `t` for the whole file: a translator that changes identity re-runs every effect.
  t: vi.fn((key: string, _options?: Record<string, unknown>) => key),
  loadPages: vi.fn(),
}));

vi.mock('@/lib/user-guide/page-sentences', () => ({
  loadPageSentences: (...args: unknown[]) => world.loadPages(...args),
}));

vi.mock('@/lib/api-client', () => ({
  default: { patch: (...args: unknown[]) => world.patch(...args) },
}));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: world.user, refreshUser: async () => true }),
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({ config: world.config, loading: false, error: world.configError }),
}));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push: world.push }) }));
vi.mock('sonner', () => ({ toast: { error: world.toastError } }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: world.t, i18n: { language: 'fr' } }),
}));

vi.mock('../steps/WelcomeStep', async () => ({
  WelcomeStep: (await import('./tour-test-kit')).stepStub('welcome'),
}));
// The second step also draws something through a portal, as the notifications prompt does:
// React hands a portal's key presses to its parent, and they must not turn the page.
vi.mock('../steps/LoopStep', async () => {
  const { createPortal } = await import('react-dom');
  const Title = (await import('./tour-test-kit')).stepStub('loop');
  return {
    LoopStep: () => (
      <>
        <Title />
        <input aria-label="a field of the step" />
        {createPortal(<button type="button">drawn outside the frame</button>, document.body)}
      </>
    ),
  };
});
vi.mock('../steps/MemoryStep', async () => ({
  MemoryStep: (await import('./tour-test-kit')).stepStub('memory'),
}));
vi.mock('../steps/SignalStep', async () => ({
  SignalStep: (await import('./tour-test-kit')).stepStub('signal'),
}));
vi.mock('../steps/ToneStep', async () => ({
  ToneStep: (await import('./tour-test-kit')).stepStub('tone'),
}));
vi.mock('../steps/LookStep', async () => ({
  LookStep: (await import('./tour-test-kit')).stepStub('look'),
}));
vi.mock('../steps/PlanStep', async () => ({
  PlanStep: (await import('./tour-test-kit')).stepStub('plan'),
}));
vi.mock('../steps/StartStep', async () => ({
  StartStep: (await import('./tour-test-kit')).stepStub('start'),
}));

const COMPLETION = ['/auth/me/onboarding-preference', { onboarding_completed: true }] as const;

function openTour(user: User = newcomer(), config: AppConfig | null = configWith()) {
  world.user = user;
  world.config = config;
  const onComplete = vi.fn();
  const view = render(<OnboardingTour lng="fr" open onComplete={onComplete} />);
  return { onComplete, ...view };
}

const title = (id: string) => screen.getByRole('heading', { name: `onboarding.${id}.title` });
const primary = () =>
  screen.getByRole('button', { name: /^onboarding\.nav\.(begin|continue|open_chat)$/ });
const skip = () => screen.getByRole('button', { name: 'onboarding.skip' });

async function walkToLastStep() {
  for (let rank = 1; rank < TOUR_STEPS.length; rank += 1) await userEvent.click(primary());
}

beforeEach(() => {
  world.patch.mockReset().mockResolvedValue({ data: {} });
  world.push.mockReset();
  world.toastError.mockReset();
  world.t.mockClear();
  world.configError = null;
  world.loadPages.mockReset().mockResolvedValue({});
});

describe('what the plan will read', () => {
  it('is asked for as the tour opens: the plan has it when it is reached', () => {
    openTour();

    expect(world.loadPages).toHaveBeenCalledExactlyOnceWith('fr');
  });

  it('does not keep the tour from opening when it does not come', async () => {
    world.loadPages.mockRejectedValue(new Error('offline'));

    openTour();

    // An unanswered promise left to itself would fail this file: the plan says the failure.
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    expect(title('welcome')).toBeInTheDocument();
  });

  it('is not asked for by a tour that is not shown', () => {
    world.user = newcomer();
    world.config = configWith();

    render(<OnboardingTour lng="fr" open={false} onComplete={vi.fn()} />);

    expect(world.loadPages).not.toHaveBeenCalled();
  });
});

describe('walking the tour', () => {
  it('opens on the welcome, with no way back', () => {
    openTour();

    expect(title('welcome')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'common.previous' })).not.toBeInTheDocument();
    expect(primary()).toHaveAccessibleName('onboarding.nav.begin');
  });

  it('moves with its buttons and hands the focus to the title of the step reached', async () => {
    openTour();

    await userEvent.click(primary());
    expect(title('loop')).toHaveFocus();

    await userEvent.click(screen.getByRole('button', { name: 'common.previous' }));
    expect(title('welcome')).toHaveFocus();
  });

  it('moves with the arrows', async () => {
    openTour();

    await userEvent.keyboard('{ArrowRight}');
    expect(title('loop')).toHaveFocus();

    await userEvent.keyboard('{ArrowLeft}');
    expect(title('welcome')).toHaveFocus();

    // Nothing lies before the first step.
    await userEvent.keyboard('{ArrowLeft}');
    expect(title('welcome')).toBeInTheDocument();
  });

  it('leaves the arrows to a field, and to what is drawn outside its frame', async () => {
    openTour();
    await userEvent.click(primary());

    fireEvent.keyDown(screen.getByRole('textbox', { name: 'a field of the step' }), {
      key: 'ArrowRight',
    });
    fireEvent.keyDown(screen.getByText('drawn outside the frame'), { key: 'ArrowRight' });

    expect(title('loop')).toBeInTheDocument();
  });

  it('leaves the browser its own shortcuts', async () => {
    openTour();

    await userEvent.keyboard('{Alt>}{ArrowRight}{/Alt}');

    expect(title('welcome')).toBeInTheDocument();
  });

  it('names its last button by what it does', async () => {
    openTour();
    await walkToLastStep();

    expect(title('start')).toBeInTheDocument();
    expect(primary()).toHaveAccessibleName('onboarding.nav.open_chat');
  });
});

describe('arrowTurnsPage', () => {
  const frame = document.createElement('div');
  frame.innerHTML = '<button></button><input /><textarea></textarea><select></select>';
  const [button, input, textarea, select] = Array.from(frame.children);

  it('turns the page from a control of the frame', () => {
    expect(arrowTurnsPage(button, frame)).toBe(true);
    expect(arrowTurnsPage(frame, frame)).toBe(true);
  });

  it.each([
    ['a text field', input],
    ['a text area', textarea],
    ['a list', select],
    ['a node outside the frame', document.createElement('button')],
    ['no node at all', null],
  ])('does not from %s', (_case, target) => {
    expect(arrowTurnsPage(target, frame)).toBe(false);
  });
});

describe('what the tour counts', () => {
  it('counts the steps of the table where the instance offers them all', () => {
    openTour();

    expect(world.t).toHaveBeenCalledWith('onboarding.step_count', {
      current: 1,
      total: TOUR_STEPS.length,
    });
    expect(screen.getAllByTestId('tour-step-bar')).toHaveLength(TOUR_STEPS.length);
  });

  it('counts one less where the memory is not offered, and walks past it both ways', async () => {
    openTour(newcomer(), configWith({ memory: false }));

    expect(world.t).toHaveBeenCalledWith('onboarding.step_count', {
      current: 1,
      total: TOUR_STEPS.length - 1,
    });
    expect(screen.getAllByTestId('tour-step-bar')).toHaveLength(TOUR_STEPS.length - 1);

    await userEvent.click(primary());
    await userEvent.click(primary());
    expect(title('signal')).toHaveFocus();
    expect(world.t).toHaveBeenCalledWith('onboarding.step_count', {
      current: 3,
      total: TOUR_STEPS.length - 1,
    });

    await userEvent.click(screen.getByRole('button', { name: 'common.previous' }));
    expect(title('loop')).toHaveFocus();
  });

  it('opens once the instance has answered, or has failed to', () => {
    const { rerender } = openTour(newcomer(), null);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    // What is not known is not offered: the tour opens without the memory.
    world.configError = new Error('down');
    rerender(<OnboardingTour lng="fr" open onComplete={vi.fn()} />);

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(world.t).toHaveBeenCalledWith('onboarding.step_count', {
      current: 1,
      total: TOUR_STEPS.length - 1,
    });
  });
});

describe('ending the tour', () => {
  it('the last button persists the completion, then opens the chat with the chosen sentence', async () => {
    const { onComplete } = openTour();
    await walkToLastStep();

    await userEvent.click(primary());

    expect(world.patch).toHaveBeenCalledWith(...COMPLETION);
    expect(onComplete).toHaveBeenCalled();
    expect(world.push).toHaveBeenCalledWith(chatDraftHref('fr', 'chat.starters.capabilities'));
  });

  it('does not navigate when the completion fails, says why, and stays on the step', async () => {
    const { onComplete } = openTour();
    await walkToLastStep();
    world.patch.mockRejectedValueOnce(new Error('boom'));

    await userEvent.click(primary());

    await waitFor(() => expect(world.toastError).toHaveBeenCalledWith('onboarding.save_error'));
    expect(primary()).not.toHaveAttribute('aria-busy', 'true');
    expect(onComplete).not.toHaveBeenCalled();
    expect(world.push).not.toHaveBeenCalled();
    expect(title('start')).toBeInTheDocument();
    // Nothing is lost: the same button tries again.
    await userEvent.click(primary());
    expect(onComplete).toHaveBeenCalled();
  });

  it('« Passer la visite » persists and closes, with no navigation', async () => {
    const { onComplete } = openTour();

    await userEvent.click(skip());

    expect(world.patch).toHaveBeenCalledWith(...COMPLETION);
    expect(onComplete).toHaveBeenCalled();
    expect(world.push).not.toHaveBeenCalled();
  });

  it('keeps the busy button focused, refuses the others and saves once', async () => {
    let answer: (value: unknown) => void = () => {};
    const { onComplete } = openTour();
    world.patch.mockImplementationOnce(() => new Promise(resolve => (answer = resolve)));

    await userEvent.click(skip());

    // Busy, never disabled: the button pressed keeps the keyboard.
    expect(skip()).toHaveFocus();
    expect(skip()).not.toBeDisabled();
    expect(skip()).toHaveAttribute('aria-busy', 'true');
    // Its neighbour refuses meanwhile, and says so, without leaving the tab order.
    expect(primary()).toHaveAttribute('aria-disabled', 'true');
    expect(primary()).not.toBeDisabled();
    await userEvent.click(primary());
    expect(title('welcome')).toBeInTheDocument();
    await userEvent.click(skip());
    expect(world.patch).toHaveBeenCalledTimes(1);

    answer({ data: {} });
    await waitFor(() => expect(onComplete).toHaveBeenCalled());
  });
});

/**
 * Replayed from the help page, the tour belongs to an account that finished it: nothing is left
 * to record. Recording it again only added a way to fail, and the tour has no other way out —
 * a server that did not answer held the reader in a dialogue they had opened to look at.
 */
describe('ending a tour replayed by an account that had finished it', () => {
  const returning = () => newcomer({ onboarding_completed: true });

  it('« Passer la visite » closes it and records nothing', async () => {
    const { onComplete } = openTour(returning());

    await userEvent.click(skip());

    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(world.patch).not.toHaveBeenCalled();
    expect(world.push).not.toHaveBeenCalled();
  });

  it('the last button opens the chat with the chosen sentence, and records nothing', async () => {
    const { onComplete } = openTour(returning());
    await walkToLastStep();

    await userEvent.click(primary());

    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(world.push).toHaveBeenCalledWith(chatDraftHref('fr', 'chat.starters.capabilities'));
    expect(world.patch).not.toHaveBeenCalled();
  });

  it('ends even when the server does not answer: no way out of it waits for the server', async () => {
    world.patch.mockRejectedValue(new Error('unreachable'));
    const { onComplete } = openTour(returning());

    await userEvent.click(skip());

    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(world.toastError).not.toHaveBeenCalled();
  });

  it('gives the keyboard back to the button that opened it', async () => {
    world.user = returning();
    world.config = configWith();
    // The help page's own shape: a button, and the tour drawn only while it is asked for.
    function HelpPage() {
      const [asked, setAsked] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setAsked(true)}>
            see the tour again
          </button>
          {asked ? <OnboardingTour lng="fr" open onComplete={() => setAsked(false)} /> : null}
        </>
      );
    }
    render(<HelpPage />);
    const opener = screen.getByRole('button', { name: 'see the tour again' });

    await userEvent.click(opener);
    await waitFor(() => expect(title('welcome')).toHaveFocus());
    await userEvent.click(skip());

    // The dialogue has no trigger of its own for the keyboard to return to: it remembers who had it.
    await waitFor(() => expect(opener).toHaveFocus());
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
