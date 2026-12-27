/**
 * ToneStep — the person chooses how LIA speaks to them, and hears the difference.
 *
 * The choice is real: it goes through the application's own door for the
 * personality, and what the step shows as chosen is what the server says is in
 * force (a new account has chosen nothing, and the instance's default is in
 * force all the same).
 */
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { UsePersonalityReturn } from '@/hooks/usePersonality';
import type { PersonalityListItem } from '@/types/personality';

import { TOUR_TONE_CODES } from '../steps/tone-cards';
import { ToneStep } from '../steps/ToneStep';
import { inTour, type TourSetting } from './tour-test-kit';

const personality = (code: string): PersonalityListItem => ({
  id: `p-${code}`,
  code,
  emoji: '🙂',
  is_default: code === 'cynic',
  title: `title of ${code}`,
  description: `description of ${code}`,
});

const five = TOUR_TONE_CODES.map(personality);
const [normal, friend, , , cynic] = five;
const philosopher = personality('philosopher');

const world = vi.hoisted(() => ({
  door: null as unknown,
  said: [] as [string, { count?: number } | undefined][],
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));

const door = () => world.door as UsePersonalityReturn;
/** What the door answers, changed in place: the step reads it again at its next render. */
const answer = (changes: Partial<UsePersonalityReturn>) => Object.assign(door(), changes);

vi.mock('@/hooks/usePersonality', () => ({ usePersonality: () => world.door }));
vi.mock('sonner', () => ({ toast: world.toast }));
vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => true }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, options?: { count?: number }) => {
      world.said.push([key, options]);
      return key;
    },
    i18n: { language: 'fr' },
  }),
}));
vi.mock('../TourHost', () => ({
  TourHost: ({ line, expression }: { line: string; expression: string }) => (
    <p data-testid="host" data-expression={expression}>
      {line}
    </p>
  ),
}));

const renderTone = (setting: TourSetting = {}) =>
  render(<ToneStep />, { wrapper: inTour(setting) });
const host = () => screen.getByTestId('host');
const stage = () => screen.getByRole('region', { name: 'onboarding.tone.stage_label' });
const card = (item: PersonalityListItem) => screen.getByRole('button', { name: item.title });
/** LIA's answer as it is read: it is also drawn letter by letter, for the eye alone. */
const answered = (text: string) => within(stage()).queryByText(text, { selector: '.sr-only' });
const countSaid = (key: string) => world.said.filter(([said]) => said === key).at(-1)?.[1]?.count;

beforeEach(() => {
  world.said = [];
  for (const spy of Object.values(world.toast)) spy.mockReset();
  world.door = {
    personalities: five,
    currentPersonality: cynic,
    currentPersonalityId: null,
    loading: false,
    refreshing: false,
    updating: false,
    error: null,
    // The store's own behaviour on a save that lands: the personality in force is the one asked.
    updatePersonality: vi.fn(async (id: string | null) => {
      answer({
        currentPersonality: five.find(item => item.id === id) ?? null,
        currentPersonalityId: id,
      });
    }),
    refetch: vi.fn(async () => {}),
  } satisfies UsePersonalityReturn;
});

describe('the tone in force', () => {
  it('is shown as chosen, though the account chose none', () => {
    renderTone();

    expect(card(cynic)).toHaveAttribute('aria-pressed', 'true');
    for (const other of [normal, friend])
      expect(card(other)).toHaveAttribute('aria-pressed', 'false');
  });

  it('stands, like the others, on the card’s ground: the tour draws them on the page’s', () => {
    renderTone();

    for (const tone of [cynic, normal, friend]) expect(card(tone)).toHaveClass('bg-card');
    expect(card(normal)).not.toHaveClass('bg-background');
  });

  it('is the one the stage answers in, with the face that goes with it', () => {
    renderTone();

    expect(within(stage()).getByText('onboarding.tone.question')).toBeInTheDocument();
    expect(answered('onboarding.tone.samples.cynic')).toBeInTheDocument();
    // The answer is signed: which tone speaks is said, not left to be guessed from the words.
    expect(within(stage()).getByText(cynic.title)).toBeInTheDocument();
    expect(within(stage()).getByText('onboarding.tone.legend')).toBeInTheDocument();
    expect(host()).toHaveTextContent('onboarding.tone.line');
    expect(host()).toHaveAttribute('data-expression', 'wink');
  });

  it('shows its own description where the tour has no answer written in it', () => {
    answer({ personalities: [...five, philosopher], currentPersonality: philosopher });

    renderTone();

    expect(card(philosopher)).toHaveAttribute('aria-pressed', 'true');
    expect(answered(philosopher.description)).toBeInTheDocument();
    expect(within(stage()).getByText(philosopher.title)).toBeInTheDocument();
    // The legend speaks of the facts of the written answers: it has nothing to say of a description.
    expect(within(stage()).queryByText('onboarding.tone.legend')).not.toBeInTheDocument();
    expect(host()).toHaveAttribute('data-expression', 'neutral');
  });
});

describe('choosing a tone', () => {
  it('saves it through the personality door, and LIA answers in it', async () => {
    renderTone();

    await userEvent.click(card(friend));

    expect(door().updatePersonality).toHaveBeenCalledExactlyOnceWith(friend.id);
    await waitFor(() => expect(card(friend)).toHaveAttribute('aria-pressed', 'true'));
    expect(answered('onboarding.tone.samples.friend')).toBeInTheDocument();
    expect(answered('onboarding.tone.samples.cynic')).not.toBeInTheDocument();
    expect(within(stage()).getByText(friend.title)).toBeInTheDocument();
    expect(host()).toHaveTextContent('onboarding.tone.lines.friend');
    expect(host()).toHaveAttribute('data-expression', 'tender');
    expect(card(friend)).toHaveFocus();
  });

  it('answers a tone it has no line for in plain words', async () => {
    const fill = personality('pirate');
    answer({ personalities: [normal, fill], currentPersonality: normal });
    (door().updatePersonality as ReturnType<typeof vi.fn>).mockImplementation(async () => {
      answer({ currentPersonality: fill, currentPersonalityId: fill.id });
    });
    renderTone();

    await userEvent.click(card(fill));

    await waitFor(() => expect(host()).toHaveTextContent('onboarding.tone.lines.other'));
  });

  it('writes nothing when the tone pressed is the one in force', async () => {
    renderTone();

    await userEvent.click(card(cynic));

    expect(door().updatePersonality).not.toHaveBeenCalled();
    expect(host()).toHaveTextContent('onboarding.tone.line');
  });

  it('refuses a second choice while the first is being saved, and shows which one it is', async () => {
    let land: () => void = () => {};
    (door().updatePersonality as ReturnType<typeof vi.fn>).mockImplementation(
      () =>
        new Promise<void>(resolve => {
          land = () => {
            answer({ currentPersonality: friend, currentPersonalityId: friend.id });
            resolve();
          };
        })
    );
    renderTone();

    await userEvent.click(card(friend));
    await userEvent.click(card(normal));

    expect(door().updatePersonality).toHaveBeenCalledTimes(1);
    expect(card(friend)).toHaveAttribute('aria-busy', 'true');
    expect(card(normal)).toHaveAttribute('aria-disabled', 'true');
    expect(card(normal)).not.toBeDisabled();

    await act(async () => land());

    expect(card(friend)).not.toHaveAttribute('aria-busy');
    expect(card(normal)).not.toHaveAttribute('aria-disabled', 'true');
  });

  it('says a save that failed in the application’s words, and keeps the tone that was', async () => {
    (door().updatePersonality as ReturnType<typeof vi.fn>).mockRejectedValue(new Error('refused'));
    renderTone();

    await userEvent.click(card(friend));

    await waitFor(() =>
      expect(world.toast.error).toHaveBeenCalledExactlyOnceWith('personality.update_error')
    );
    expect(card(cynic)).toHaveAttribute('aria-pressed', 'true');
    expect(answered('onboarding.tone.samples.cynic')).toBeInTheDocument();
    expect(host()).toHaveTextContent('onboarding.tone.line');
    expect(card(friend)).not.toHaveAttribute('aria-disabled', 'true');
  });
});

describe('on a narrow frame', () => {
  const narrow: TourSetting = { tour: { narrow: true } };

  it('draws each tone as a tile: its name whole under its picture, and no description', () => {
    renderTone(narrow);

    expect(card(cynic)).toHaveAttribute('aria-pressed', 'true');
    expect(card(friend)).toHaveAttribute('aria-pressed', 'false');
    expect(card(friend)).toHaveTextContent(friend.title);
    for (const tone of five) expect(screen.queryByText(tone.description)).not.toBeInTheDocument();
  });

  it('saves a tone through the same door, and LIA answers in it', async () => {
    renderTone(narrow);

    await userEvent.click(card(friend));

    expect(door().updatePersonality).toHaveBeenCalledExactlyOnceWith(friend.id);
    await waitFor(() => expect(card(friend)).toHaveAttribute('aria-pressed', 'true'));
    expect(answered('onboarding.tone.samples.friend')).toBeInTheDocument();
    expect(card(friend)).toHaveFocus();
  });

  it('refuses a second choice while the first is being saved, without leaving the tab order', async () => {
    (door().updatePersonality as ReturnType<typeof vi.fn>).mockImplementation(
      () => new Promise<void>(() => {})
    );
    renderTone(narrow);

    await userEvent.click(card(friend));
    await userEvent.click(card(normal));

    expect(door().updatePersonality).toHaveBeenCalledTimes(1);
    expect(card(friend)).toHaveAttribute('aria-busy', 'true');
    expect(card(normal)).toHaveAttribute('aria-disabled', 'true');
    expect(card(normal)).not.toBeDisabled();
  });
});

describe('the list of personalities', () => {
  it('is counted from what the instance holds, never from a number the tour knows', () => {
    answer({ personalities: [...five, philosopher, personality('pirate')] });

    renderTone();

    expect(countSaid('onboarding.tone.lede')).toBe(7);
    expect(screen.getByText(/onboarding\.tone\.lede_some/)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { pressed: false })).toHaveLength(4);
  });

  it('does not say « a few of them » when it shows them all', () => {
    renderTone();

    expect(countSaid('onboarding.tone.lede')).toBe(5);
    expect(screen.getByText(/onboarding\.tone\.lede_all/)).toBeInTheDocument();
    expect(screen.queryByText(/onboarding\.tone\.lede_some/)).not.toBeInTheDocument();
  });

  it('waits without a card while it is being read', () => {
    answer({ personalities: [], currentPersonality: null, loading: true });

    renderTone();

    expect(screen.queryAllByRole('button', { pressed: false })).toHaveLength(0);
    expect(screen.getByRole('status', { name: 'common.loading' })).toBeInTheDocument();
    expect(screen.getByText('onboarding.tone.lede_wait')).toBeInTheDocument();
  });

  it('says so when it does not come, and leaves the person free to go on', () => {
    answer({ personalities: [], currentPersonality: null, error: new Error('unreachable') });

    renderTone();

    expect(screen.getByRole('alert')).toHaveTextContent('personality.load_error');
    expect(screen.queryAllByRole('button', { pressed: true })).toHaveLength(0);
    expect(screen.queryByRole('region', { name: 'onboarding.tone.stage_label' })).toBeNull();
    // Where every tone is found again is still said: the settings do not depend on this read.
    expect(screen.getByText('onboarding.tone.settings_hint')).toBeInTheDocument();
  });

  it('keeps the cards it has when a later read fails', () => {
    answer({ error: new Error('unreachable') });

    renderTone();

    expect(card(cynic)).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});
