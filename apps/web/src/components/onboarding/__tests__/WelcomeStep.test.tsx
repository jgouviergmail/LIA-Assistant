/**
 * WelcomeStep — who LIA is in one sentence, and what the tour holds.
 *
 * What it holds is read from the steps THIS instance offers: the programme
 * names no step that will not come, counts the ones that will, and the sentence
 * that introduces LIA claims no memory where there is none.
 */
import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { WelcomeStep } from '../steps/WelcomeStep';
import { inTour, type TourSetting } from './tour-test-kit';

const world = vi.hoisted(() => ({
  reduced: false,
  t: vi.fn((key: string, _options?: Record<string, unknown>) => key),
}));

vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => world.reduced }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: world.t, i18n: { language: 'fr' } }),
}));
// The companion has its own tests; here it is what the step asks of it.
vi.mock('../TourHost', () => ({
  TourHost: (props: { line: string; expression: string; size?: string; speaking?: boolean }) => (
    <p
      data-testid="host"
      data-expression={props.expression}
      data-size={props.size}
      data-speaking={String(props.speaking ?? true)}
    >
      {props.line}
    </p>
  ),
}));

const renderWelcome = (setting: TourSetting = {}) =>
  render(<WelcomeStep />, { wrapper: inTour(setting) });

const host = () => screen.getByTestId('host');

beforeEach(() => {
  // At rest unless a test plays the scene: the end is what most of them read.
  world.reduced = true;
  world.t.mockClear();
});

describe('who greets', () => {
  it('greets the person by the first name the account holds', () => {
    renderWelcome({ user: { full_name: 'Alex Martin' } });

    expect(world.t).toHaveBeenCalledWith('onboarding.welcome.line_named', { name: 'Alex' });
    expect(host()).toHaveTextContent('onboarding.welcome.line_named');
  });

  it.each([[undefined], ['']])('greets without a name when the account holds %j', full_name => {
    renderWelcome({ user: { full_name } });

    expect(host()).toHaveTextContent('onboarding.welcome.line');
    expect(world.t).not.toHaveBeenCalledWith('onboarding.welcome.line_named', expect.anything());
  });

  it('stands larger than on the other steps', () => {
    renderWelcome();

    expect(host()).toHaveAttribute('data-size', 'hero');
  });
});

describe('the programme', () => {
  const counts = () =>
    world.t.mock.calls
      .filter(([key]) => key === 'onboarding.welcome.steps')
      .map(([, options]) => options?.count);

  it('names, act by act, the steps that follow, and counts them', () => {
    renderWelcome();

    const programme = screen.getByRole('region', { name: 'onboarding.welcome.stage_label' });
    for (const act of ['understand', 'personalise', 'start'])
      expect(programme).toHaveTextContent(`onboarding.acts.${act}`);
    for (const step of ['loop', 'memory', 'signal', 'tone', 'look', 'plan', 'start'])
      expect(programme).toHaveTextContent(`onboarding.${step}.programme`);
    // The welcome does not announce itself.
    expect(programme).not.toHaveTextContent('onboarding.welcome.programme');
    expect(counts()).toEqual([3, 2, 2]);
  });

  it('names no step this instance does not offer, and counts without it', () => {
    renderWelcome({ capabilities: { memory: false } });

    expect(screen.queryByText(/onboarding\.memory\.programme/)).not.toBeInTheDocument();
    expect(counts()).toEqual([2, 2, 2]);
  });

  it('introduces LIA with no memory where there is none', () => {
    renderWelcome({ capabilities: { memory: false } });

    expect(screen.getByText('onboarding.welcome.lede_plain')).toBeInTheDocument();
    expect(screen.queryByText('onboarding.welcome.lede')).not.toBeInTheDocument();
  });

  it('introduces LIA with its memory where it is offered', () => {
    renderWelcome();

    expect(screen.getByText('onboarding.welcome.lede')).toBeInTheDocument();
  });

  it('says where the tour can be seen again', () => {
    renderWelcome();

    expect(screen.getByText('onboarding.welcome.replay_hint')).toBeInTheDocument();
  });
});

describe('the companion wakes', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('opens its eyes, then speaks, then smiles', () => {
    world.reduced = false;
    renderWelcome();

    expect(host()).toHaveAttribute('data-expression', 'sleep');
    expect(host()).toHaveAttribute('data-speaking', 'false');

    act(() => void vi.advanceTimersByTime(900));
    expect(host()).toHaveAttribute('data-expression', 'sleepy');
    expect(host()).toHaveAttribute('data-speaking', 'false');

    act(() => void vi.advanceTimersByTime(520));
    expect(host()).toHaveAttribute('data-expression', 'neutral');
    expect(host()).toHaveAttribute('data-speaking', 'true');

    act(() => void vi.advanceTimersByTime(380));
    expect(host()).toHaveAttribute('data-expression', 'joy');
  });

  it('is awake and speaking at once when motion is reduced', () => {
    renderWelcome();

    expect(host()).toHaveAttribute('data-expression', 'joy');
    expect(host()).toHaveAttribute('data-speaking', 'true');
  });
});
