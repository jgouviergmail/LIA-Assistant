/**
 * PlanStep — the map of the application, and what each page is for.
 *
 * The map is the header's own row (`offeredNavEntries`): what the instance does
 * not offer this account is not on it. What a page is for is the guide's own
 * sentence, read through the guide's door; the step writes none.
 */
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { offeredNavEntries } from '@/components/dashboard/offered-destinations';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import type { GuidePageName } from '@/lib/user-guide/references';

import { PlanStep } from '../steps/PlanStep';
import { configWith, inTour, type TourSetting } from './tour-test-kit';

type Pages = Readonly<Partial<Record<GuidePageName, string>>>;

const SENTENCES: Pages = {
  home: 'what the home page is for',
  chat: 'what the chat is for',
  tools: 'what the tools are for',
  relations: 'what the relations are for',
  weather: 'what the weather is for',
  settings: 'what the settings are for',
};

const world = vi.hoisted(() => ({ reduced: true, pages: null as unknown }));

vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => world.reduced }));
vi.mock('../steps/plan-pages', () => ({ usePlanPages: () => world.pages }));
vi.mock('../TourHost', () => ({
  TourHost: ({ line, expression }: { line: string; expression: string }) => (
    <p data-testid="host" data-expression={expression}>
      {line}
    </p>
  ),
}));

const renderPlan = (setting: TourSetting = {}) =>
  render(<PlanStep />, { wrapper: inTour(setting) });
const host = () => screen.getByTestId('host');
const stage = () => screen.getByRole('region', { name: 'onboarding.plan.stage_label' });
const page = (label: string) => within(stage()).getByRole('button', { name: label });
const detail = () => screen.getByTestId('plan-detail');
const pressed = () =>
  within(stage())
    .getAllByRole('button', { pressed: true })
    .map(button => button.getAttribute('aria-label') ?? button.textContent);

beforeEach(() => {
  world.reduced = true;
  world.pages = SENTENCES;
});

describe('the map', () => {
  it('shows only what this instance offers this account', () => {
    renderPlan({ capabilities: { workbench: false } });

    expect(within(stage()).queryByRole('button', { name: 'navigation.tools' })).toBeNull();
    expect(page('navigation.chat')).toBeInTheDocument();
    expect(page('navigation.dashboard')).toBeInTheDocument();
  });

  it('holds every page the header offers, and no other', () => {
    renderPlan();
    const offered = offeredNavEntries(configWith(), false).flatMap(entry =>
      entry.kind === 'group' ? entry.destinations : [entry.destination]
    );

    const drawn = within(stage())
      .getAllByRole('button', { pressed: false })
      .concat(within(stage()).getAllByRole('button', { pressed: true }))
      .map(button => button.textContent);

    expect(drawn.sort()).toEqual(offered.map(destination => destination.labelKey).sort());
  });

  it('gathers the first pages as the essentials, and names each group of the header', () => {
    renderPlan();

    const essentials = screen.getByRole('group', { name: 'onboarding.plan.essentials' });
    expect(
      within(essentials).getByRole('button', { name: 'navigation.dashboard' })
    ).toBeInTheDocument();
    expect(within(essentials).getByRole('button', { name: 'navigation.chat' })).toBeInTheDocument();
    const training = screen.getByRole('group', { name: 'navigation.training' });
    expect(within(training).getByRole('button', { name: 'navigation.focus' })).toBeInTheDocument();
    const more = screen.getByRole('group', { name: 'onboarding.plan.more' });
    expect(within(more).getByRole('button', { name: 'navigation.settings' })).toBeInTheDocument();
    expect(within(more).getByRole('button', { name: 'navigation.faq' })).toBeInTheDocument();
  });

  it('shows the pages of a group, never the settings sections the header lists with them', () => {
    renderPlan();

    for (const meta of Object.values(SETTINGS_SEARCH_META))
      expect(within(stage()).queryByRole('button', { name: meta.titleKey })).toBeNull();
  });
});

describe('a page touched', () => {
  it('says what it is for, in the guide’s own sentence', async () => {
    renderPlan();

    await userEvent.click(page('navigation.chat'));

    expect(pressed()).toEqual(['navigation.chat']);
    expect(detail()).toHaveTextContent('navigation.chat');
    expect(detail()).toHaveTextContent('what the chat is for');
    expect(page('navigation.chat')).toHaveFocus();
  });

  it('keeps its name, and shows no hole, where the guide has no sentence for it', async () => {
    renderPlan();

    await userEvent.click(page('navigation.notifications'));

    expect(detail()).toHaveTextContent('navigation.notifications');
    expect(detail()).not.toHaveTextContent('undefined');
    expect(detail().querySelector('p')).toBeNull();
  });

  it('is named all the same while the guide’s sentences have not come, or never do', async () => {
    world.pages = null;
    renderPlan();

    await userEvent.click(page('navigation.settings'));

    expect(detail()).toHaveTextContent('navigation.settings');
    expect(detail()).not.toHaveTextContent(/undefined|null/);
  });
});

describe('the room of the page being shown', () => {
  /** The copies that only take room: laid out, unseen, unread. */
  const copiesOf = (sentence: string) =>
    screen.getAllByText(sentence).filter(node => node.closest('[aria-hidden="true"]') !== null);

  it('is the longest page’s: every page of the map is laid out in it, hidden from every reader', () => {
    renderPlan({ tour: { narrow: true } });

    for (const sentence of Object.values(SENTENCES)) expect(copiesOf(sentence)).toHaveLength(1);
    // What is said aloud is the page being shown, and no other.
    expect(detail()).toHaveTextContent('what the home page is for');
    expect(detail()).not.toHaveTextContent('what the chat is for');
    expect(detail().closest('[aria-hidden="true"]')).toBeNull();
  });

  it('does not change with the page touched: the copies stay, the words said change', async () => {
    renderPlan({ tour: { narrow: true } });
    const before = copiesOf('what the settings are for');

    await userEvent.click(page('navigation.settings'));

    expect(copiesOf('what the settings are for')).toEqual(before);
    expect(detail()).toHaveTextContent('what the settings are for');
    expect(detail()).not.toHaveTextContent('what the home page is for');
  });
});

describe('the card of the page being shown, where a frame is too small to hold it in sight', () => {
  afterEach(() => vi.restoreAllMocks());

  it('is brought into sight by a touch, at once for a reader who asked for less motion', async () => {
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');
    renderPlan({ tour: { narrow: true } });
    expect(scrolled).not.toHaveBeenCalled();

    await userEvent.click(page('navigation.settings'));

    expect(scrolled).toHaveBeenCalledTimes(1);
    expect(scrolled.mock.contexts[0]).toBe(detail());
    expect(scrolled).toHaveBeenCalledWith({ block: 'nearest', behavior: 'auto' });
  });

  it('is brought there smoothly for the others', async () => {
    world.reduced = false;
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');
    renderPlan({ tour: { narrow: true } });

    await userEvent.click(page('navigation.settings'));

    expect(scrolled).toHaveBeenCalledWith({ block: 'nearest', behavior: 'smooth' });
  });

  it('is never scrolled to by the walk: the page moves for the person alone', () => {
    world.reduced = false;
    vi.useFakeTimers();
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');
    try {
      renderPlan({ tour: { narrow: true } });

      act(() => void vi.advanceTimersByTime(900 + 4 * 1_500));

      expect(pressed()).toEqual(['navigation.dashboard']);
      expect(scrolled).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it('stays clear of the first pages: they stand outside the part of the map it is held over', () => {
    renderPlan({ tour: { narrow: true } });
    const essentials = screen.getByRole('group', { name: 'onboarding.plan.essentials' });
    const held = detail().closest('.tour-plan-rest');

    expect(held).not.toBeNull();
    expect(held).toContainElement(screen.getByRole('group', { name: 'navigation.training' }));
    expect(held).toContainElement(screen.getByRole('group', { name: 'onboarding.plan.more' }));
    expect(held).not.toContainElement(essentials);
  });
});

describe('the first pages, beside the map', () => {
  const doors = () => screen.getByTestId('plan-doors');

  it('are named with the same sentences as on the map', () => {
    renderPlan();

    expect(within(doors()).getAllByRole('listitem')).toHaveLength(3);
    expect(doors()).toHaveTextContent('what the home page is for');
    expect(doors()).toHaveTextContent('what the chat is for');
    expect(doors()).toHaveTextContent('what the tools are for');
  });

  it('leave out what the instance does not offer', () => {
    renderPlan({ capabilities: { workbench: false } });

    expect(within(doors()).getAllByRole('listitem')).toHaveLength(2);
    expect(doors()).not.toHaveTextContent('navigation.tools');
  });

  it('are not drawn on a narrow frame: the map says it all there', () => {
    renderPlan({ tour: { narrow: true } });

    expect(screen.queryByTestId('plan-doors')).toBeNull();
  });
});

describe('the walk through the first pages', () => {
  beforeEach(() => {
    world.reduced = false;
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it('goes from the home page to the chat, to the tools, and back home', () => {
    renderPlan();
    expect(pressed()).toEqual(['navigation.dashboard']);
    expect(host()).toHaveAttribute('data-expression', 'attentive');

    act(() => void vi.advanceTimersByTime(900 + 1_500));
    expect(pressed()).toEqual(['navigation.chat']);
    expect(detail()).toHaveTextContent('what the chat is for');

    act(() => void vi.advanceTimersByTime(1_500));
    expect(pressed()).toEqual(['navigation.tools']);

    act(() => void vi.advanceTimersByTime(1_500));
    expect(pressed()).toEqual(['navigation.dashboard']);
    expect(host()).toHaveAttribute('data-expression', 'joy');
  });

  it('skips a page the instance does not offer', () => {
    renderPlan({ capabilities: { workbench: false } });

    act(() => void vi.advanceTimersByTime(900 + 1_500));
    expect(pressed()).toEqual(['navigation.chat']);

    act(() => void vi.advanceTimersByTime(1_500));
    expect(pressed()).toEqual(['navigation.dashboard']);
  });

  it('stops at the first touch: the page chosen stays', () => {
    renderPlan();

    act(() => void vi.advanceTimersByTime(900));
    act(() => page('navigation.relations').click());
    act(() => void vi.advanceTimersByTime(10_000));

    expect(pressed()).toEqual(['navigation.relations']);
    expect(host()).toHaveAttribute('data-expression', 'joy');
  });
});

describe('with reduced motion', () => {
  it('walks nowhere: the home page is shown, and the rest is the person’s to touch', () => {
    renderPlan();

    expect(pressed()).toEqual(['navigation.dashboard']);
    expect(detail()).toHaveTextContent('what the home page is for');
    expect(within(stage()).getByText('onboarding.plan.hint')).toBeInTheDocument();
  });

  it('is read aloud from the first touch: nothing moves the card, so it is live at once', () => {
    renderPlan();

    expect(detail()).toHaveAttribute('aria-live', 'polite');
  });
});

/**
 * A region reads its new words aloud when it was live BEFORE they changed: one that becomes live
 * as its words change is not reliably read. So the card is silent while the walk moves it, and
 * live from the moment nothing moves it any more — before the first touch, which is then heard.
 */
describe('the card of the page being shown, for a screen reader', () => {
  /** The walk's own waits: LIA's line, then each of the three first pages. */
  const WALK_MS = 900 + 3 * 1_500;

  beforeEach(() => {
    world.reduced = false;
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it('is silent while the walk moves it: the walk is for the eye alone', () => {
    renderPlan();
    expect(detail()).toHaveAttribute('aria-live', 'off');

    act(() => void vi.advanceTimersByTime(900 + 1_500));

    expect(detail()).toHaveTextContent('what the chat is for');
    expect(detail()).toHaveAttribute('aria-live', 'off');
  });

  it('is live once the walk is over, before any touch', () => {
    renderPlan();

    act(() => void vi.advanceTimersByTime(WALK_MS + 1_000));

    expect(pressed()).toEqual(['navigation.dashboard']);
    expect(detail()).toHaveAttribute('aria-live', 'polite');
  });

  it('becomes live after the walk’s last page is drawn, never with it', () => {
    renderPlan();

    act(() => void vi.advanceTimersByTime(WALK_MS));

    // The last page is there, and the card is not live yet: its arrival is not read aloud.
    expect(detail()).toHaveTextContent('what the home page is for');
    expect(detail()).toHaveAttribute('aria-live', 'off');

    act(() => void vi.advanceTimersByTime(1_000));

    expect(detail()).toHaveTextContent('what the home page is for');
    expect(detail()).toHaveAttribute('aria-live', 'polite');
  });

  it('is live as soon as a page is touched, the walk cut short', () => {
    renderPlan();

    act(() => void vi.advanceTimersByTime(900));
    act(() => page('navigation.relations').click());

    expect(detail()).toHaveTextContent('what the relations are for');
    expect(detail()).toHaveAttribute('aria-live', 'polite');
  });
});
