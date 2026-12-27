/**
 * LoopStep — « you ask, I prepare, you decide », handled by the person.
 *
 * Nothing leaves the browser: the scene is written in advance. What the tests
 * hold is what the person is taught: a draft waits for one of three answers, a
 * request that only reads asks for none, and the cost of a turn is shown only
 * to an account that displays costs.
 */
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { formatEuro, formatNumber } from '@/lib/format';

import { LOOP_SCENARIOS, loopMoments } from '../demo/loop';
import { LoopStep } from '../steps/LoopStep';
import { inTour, type TourSetting } from './tour-test-kit';

const world = vi.hoisted(() => ({
  reduced: true,
  fetch: vi.fn(),
  t: vi.fn((key: string, _options?: Record<string, unknown>) => key),
}));

vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => world.reduced }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: world.t, i18n: { language: 'fr' } }),
}));
vi.mock('../TourHost', () => ({
  TourHost: ({ line, expression }: { line: string; expression: string }) => (
    <p data-testid="host" data-expression={expression}>
      {line}
    </p>
  ),
}));

const renderLoop = (setting: TourSetting = {}) =>
  render(<LoopStep />, { wrapper: inTour(setting) });

const host = () => screen.getByTestId('host');
const stage = () => screen.getByRole('region', { name: 'onboarding.loop.stage_label' });
const answer = (name: 'confirm' | 'edit' | 'cancel') =>
  within(stage()).getByRole('button', { name: `chat.hitl.actions.${name}` });
const queryAnswers = () =>
  within(stage()).queryAllByRole('button', { name: /^chat\.hitl\.actions\./ });
const gesture = (id: 'ask' | 'prepare' | 'decide') =>
  screen.getByText(`onboarding.loop.gestures.${id}`).closest('li');

beforeEach(() => {
  // At rest unless a test plays the scene: its end is what the person handles.
  world.reduced = true;
  world.t.mockClear();
  world.fetch.mockReset();
  vi.stubGlobal('fetch', world.fetch);
});

afterEach(() => vi.unstubAllGlobals());

describe('a request that ends on a draft', () => {
  it('waits for the person, with the three answers the chat really offers', () => {
    renderLoop();

    expect(within(stage()).getByText('onboarding.loop.scenarios.mail.ask')).toBeInTheDocument();
    expect(
      within(stage()).getByText('onboarding.loop.scenarios.mail.draft_body')
    ).toBeInTheDocument();
    expect(queryAnswers().map(button => button.textContent)).toEqual([
      'chat.hitl.actions.confirm',
      'chat.hitl.actions.edit',
      'chat.hitl.actions.cancel',
    ]);
    expect(host()).toHaveTextContent('onboarding.loop.lines.waiting');
    expect(host()).toHaveAttribute('data-expression', 'question');
    expect(gesture('decide')).toHaveAttribute('aria-current', 'step');
  });

  it('is sent once confirmed, and its answers are gone', async () => {
    renderLoop();

    await userEvent.click(answer('confirm'));

    expect(within(stage()).getByText('onboarding.loop.sent')).toBeInTheDocument();
    expect(queryAnswers()).toHaveLength(0);
    expect(host()).toHaveTextContent('onboarding.loop.lines.sent');
    expect(host()).toHaveAttribute('data-expression', 'joy');
    expect(gesture('decide')).not.toHaveAttribute('aria-current');
  });

  it('sends nothing once cancelled, and says so', async () => {
    renderLoop();

    await userEvent.click(answer('cancel'));

    expect(within(stage()).getByText('onboarding.loop.cancelled')).toBeInTheDocument();
    expect(within(stage()).queryByText('onboarding.loop.sent')).not.toBeInTheDocument();
    expect(queryAnswers()).toHaveLength(0);
    expect(host()).toHaveTextContent('onboarding.loop.lines.cancelled');
  });

  it('is shortened when edited, and still waits for an answer', async () => {
    renderLoop();

    await userEvent.click(answer('edit'));

    expect(
      within(stage()).getByText('onboarding.loop.scenarios.mail.draft_short')
    ).toBeInTheDocument();
    expect(
      within(stage()).queryByText('onboarding.loop.scenarios.mail.draft_body')
    ).not.toBeInTheDocument();
    expect(queryAnswers()).toHaveLength(3);
    expect(host()).toHaveTextContent('onboarding.loop.lines.edited');
  });

  it.each([
    ['confirm', 'onboarding.loop.sent'],
    ['cancel', 'onboarding.loop.cancelled'],
  ] as const)(
    'gives the keyboard to how it ended when its answers leave (%s)',
    async (name, ending) => {
      renderLoop();

      await userEvent.click(answer(name));

      // Not the page, and not the dialogue's own frame, where Radix drops a focus left adrift.
      expect(document.activeElement).toHaveTextContent(ending);
      expect(stage()).toContainElement(document.activeElement as HTMLElement);
    }
  );

  it('leaves the keyboard where the person put it when a read ends', async () => {
    renderLoop();
    const day = screen.getByRole('button', { name: 'onboarding.loop.scenarios.day.chip' });

    await userEvent.click(day);

    expect(day).toHaveFocus();
  });
});

describe('a request that only reads', () => {
  it.each(['day', 'place'] as const)(
    '« %s » shows an answer and asks for no approval',
    async id => {
      renderLoop();

      await userEvent.click(
        screen.getByRole('button', { name: `onboarding.loop.scenarios.${id}.chip` })
      );

      expect(
        within(stage()).getByText(`onboarding.loop.scenarios.${id}.answer`)
      ).toBeInTheDocument();
      expect(
        within(stage()).getByText(`onboarding.loop.scenarios.${id}.closing`)
      ).toBeInTheDocument();
      expect(queryAnswers()).toHaveLength(0);
      expect(host()).toHaveTextContent('onboarding.loop.lines.read');
    }
  );

  it('marks the request being shown among the three', async () => {
    renderLoop();
    const day = screen.getByRole('button', { name: 'onboarding.loop.scenarios.day.chip' });
    expect(
      screen.getByRole('button', { name: 'onboarding.loop.scenarios.mail.chip' })
    ).toHaveAttribute('aria-pressed', 'true');

    await userEvent.click(day);

    expect(day).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByRole('button', { name: 'onboarding.loop.scenarios.mail.chip' })
    ).toHaveAttribute('aria-pressed', 'false');
  });
});

describe('what a turn cost', () => {
  const costOf = (id: 'mail' | 'day') => ({
    tokens: formatNumber(LOOP_SCENARIOS[id].tokens, 'fr'),
    cost: formatEuro(LOOP_SCENARIOS[id].euros, 3, 'fr'),
  });

  it('is not shown to an account that does not display costs', async () => {
    renderLoop({ user: { tokens_display_enabled: false } });

    await userEvent.click(answer('confirm'));

    expect(world.t).not.toHaveBeenCalledWith('onboarding.loop.cost', expect.anything());
    expect(host()).toHaveTextContent('onboarding.loop.lines.sent');
    expect(host()).not.toHaveTextContent('onboarding.loop.lines.sent_cost');
  });

  it('is shown, and said, to an account that does', async () => {
    renderLoop({ user: { tokens_display_enabled: true } });

    await userEvent.click(answer('confirm'));

    expect(world.t).toHaveBeenCalledWith('onboarding.loop.cost', costOf('mail'));
    expect(host()).toHaveTextContent('onboarding.loop.lines.sent_cost');
  });

  it('is shown for a read too, in the application’s own figures', async () => {
    renderLoop({ user: { tokens_display_enabled: true } });

    await userEvent.click(
      screen.getByRole('button', { name: 'onboarding.loop.scenarios.day.chip' })
    );

    expect(world.t).toHaveBeenCalledWith('onboarding.loop.cost', costOf('day'));
  });
});

describe('the scene, played', () => {
  beforeEach(() => {
    world.reduced = false;
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  const advance = (delays: readonly number[]) => {
    for (const delay of delays) act(() => void vi.advanceTimersByTime(delay));
  };

  it('goes from the request to the draft, one gesture after the other', () => {
    renderLoop();
    const { delays, result } = loopMoments(LOOP_SCENARIOS.mail);

    expect(
      within(stage()).queryByText('onboarding.loop.scenarios.mail.ask')
    ).not.toBeInTheDocument();
    expect(gesture('ask')).toHaveAttribute('aria-current', 'step');
    expect(host()).toHaveAttribute('data-expression', 'attentive');

    advance(delays.slice(0, 1));
    expect(within(stage()).getByText('onboarding.loop.scenarios.mail.ask')).toBeInTheDocument();

    advance(delays.slice(1, 2));
    expect(gesture('prepare')).toHaveAttribute('aria-current', 'step');
    expect(host()).toHaveAttribute('data-expression', 'searching');
    expect(queryAnswers()).toHaveLength(0);

    advance(delays.slice(2, result));
    expect(queryAnswers()).toHaveLength(3);
    expect(gesture('decide')).toHaveAttribute('aria-current', 'step');
  });

  it('plays again from the start when asked', async () => {
    renderLoop();
    advance(loopMoments(LOOP_SCENARIOS.mail).delays);
    expect(queryAnswers()).toHaveLength(3);

    act(() => screen.getByRole('button', { name: 'onboarding.replay' }).click());

    expect(queryAnswers()).toHaveLength(0);
    expect(
      within(stage()).queryByText('onboarding.loop.scenarios.mail.ask')
    ).not.toBeInTheDocument();
  });
});

describe('what the demonstration costs', () => {
  it('asks nothing of the server, whatever the person does', async () => {
    renderLoop({ user: { tokens_display_enabled: true } });

    await userEvent.click(answer('edit'));
    await userEvent.click(answer('confirm'));
    await userEvent.click(
      screen.getByRole('button', { name: 'onboarding.loop.scenarios.place.chip' })
    );

    expect(world.fetch).not.toHaveBeenCalled();
  });
});
