/**
 * MemoryStep — what LIA remembers changes what it answers, and it is the
 * person's to erase. The demonstration is local to the step: nothing is read
 * from, or written to, the person's real memory.
 */
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { MemoryStep } from '../steps/MemoryStep';
import { inTour } from './tour-test-kit';

const world = vi.hoisted(() => ({ reduced: true, fetch: vi.fn() }));

vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => world.reduced }));
vi.mock('../TourHost', () => ({
  TourHost: ({ line, expression }: { line: string; expression: string }) => (
    <p data-testid="host" data-expression={expression}>
      {line}
    </p>
  ),
}));

const renderMemory = () => render(<MemoryStep />, { wrapper: inTour() });
const host = () => screen.getByTestId('host');
const stage = () => screen.getByRole('region', { name: 'onboarding.memory.stage_label' });
/** What is read: an answer also stands hidden in the scene, to keep its room (see below). */
const READ = { ignore: '[aria-hidden="true"], [aria-hidden="true"] *' };
const answered = (state: 'kept' | 'erased') =>
  within(stage()).queryByText(`onboarding.memory.answer_${state}`, READ);
/** Whether `first` stands before `second` in the page. */
const precedes = (first: Element, second: Element) =>
  Boolean(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING);

beforeEach(() => {
  world.reduced = true;
  world.fetch.mockReset();
  vi.stubGlobal('fetch', world.fetch);
});

afterEach(() => vi.unstubAllGlobals());

describe('a memory, kept then erased', () => {
  it('answers with what it remembers', () => {
    renderMemory();

    expect(within(stage()).getByText('onboarding.memory.say')).toBeInTheDocument();
    expect(within(stage()).getByText('onboarding.memory.fact')).toBeInTheDocument();
    expect(answered('kept')).toBeInTheDocument();
    expect(answered('erased')).not.toBeInTheDocument();
    expect(within(stage()).getByText('onboarding.memory.hint_erase')).toBeInTheDocument();
  });

  it('tells the story in its order: the fact is kept where it was said, before the weeks go by', () => {
    renderMemory();
    const said = within(stage()).getByText('onboarding.memory.say');
    const kept = within(stage()).getByText('onboarding.memory.fact');
    const later = within(stage()).getByText('onboarding.memory.later');
    const answer = answered('kept') as HTMLElement;

    expect(precedes(said, kept)).toBe(true);
    expect(precedes(kept, later)).toBe(true);
    expect(precedes(later, answer)).toBe(true);
  });

  it('keeps the room of both answers, so that erasing changes the words and moves nothing', async () => {
    renderMemory();
    const rooms = () =>
      (['kept', 'erased'] as const).map(
        state => within(stage()).getAllByText(`onboarding.memory.answer_${state}`).length
      );

    // Each answer has its room, hidden from a reader; the one given is drawn over them.
    expect(rooms()).toEqual([2, 1]);

    await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.erase' }));

    expect(rooms()).toEqual([1, 2]);
  });

  it('answers otherwise once the memory is erased, and gives the keyboard to its way back', async () => {
    renderMemory();

    await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.erase' }));

    expect(answered('erased')).toBeInTheDocument();
    expect(answered('kept')).not.toBeInTheDocument();
    expect(within(stage()).queryByText('onboarding.memory.fact')).not.toBeInTheDocument();
    expect(within(stage()).getByText('onboarding.memory.erased')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'onboarding.memory.restore' })).toHaveFocus();
    expect(host()).toHaveTextContent('onboarding.memory.lines.erased');
    expect(within(stage()).getByText('onboarding.memory.hint_restore')).toBeInTheDocument();
  });

  it('answers as before once it is restored, the keyboard back on what erases', async () => {
    renderMemory();
    await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.erase' }));

    await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.restore' }));

    expect(answered('kept')).toBeInTheDocument();
    expect(answered('erased')).not.toBeInTheDocument();
    expect(within(stage()).getByText('onboarding.memory.fact')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'onboarding.memory.erase' })).toHaveFocus();
    expect(host()).toHaveTextContent('onboarding.memory.lines.restored');
  });

  it('says what a memory is the person’s to do, and what LIA never keeps', () => {
    renderMemory();

    for (const key of ['reads', 'corrects', 'erases'])
      expect(screen.getByText(`onboarding.memory.${key}`)).toBeInTheDocument();
    expect(screen.getByText('onboarding.memory.secret')).toBeInTheDocument();
  });

  it('touches nothing of the person’s real memory', async () => {
    renderMemory();

    await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.erase' }));
    await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.restore' }));

    expect(world.fetch).not.toHaveBeenCalled();
  });
});

describe('the scene, played', () => {
  beforeEach(() => {
    world.reduced = false;
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it('says the fact, keeps it, then answers with it three weeks later', () => {
    renderMemory();

    expect(within(stage()).queryByText('onboarding.memory.say')).not.toBeInTheDocument();
    expect(host()).toHaveAttribute('data-expression', 'attentive');

    act(() => void vi.advanceTimersByTime(600));
    expect(within(stage()).getByText('onboarding.memory.say')).toBeInTheDocument();
    expect(within(stage()).queryByText('onboarding.memory.fact')).not.toBeInTheDocument();

    act(() => void vi.advanceTimersByTime(800));
    expect(within(stage()).getByText('onboarding.memory.fact')).toBeInTheDocument();
    expect(host()).toHaveAttribute('data-expression', 'joy');
    expect(within(stage()).queryByText('onboarding.memory.later')).not.toBeInTheDocument();
    expect(within(stage()).queryByText('onboarding.memory.answer_kept')).not.toBeInTheDocument();

    act(() => void vi.advanceTimersByTime(5_000));
    expect(within(stage()).getByText('onboarding.memory.later')).toBeInTheDocument();
    expect(within(stage()).getByText('onboarding.memory.ask')).toBeInTheDocument();
    expect(answered('kept')).toBeInTheDocument();
  });
});
