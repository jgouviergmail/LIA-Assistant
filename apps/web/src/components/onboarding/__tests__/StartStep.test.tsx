/**
 * StartStep — the first request, and where to learn more.
 *
 * The sentences offered are the chat's own starters; what comes next is the
 * home page's own list, read by its own rules; the guide and the help page are
 * left for through the tour's one way out, which records the end of the tour
 * before it navigates.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { languages } from '@/i18n/settings';
import { CHAT_STARTER_IDS, starterTextKey } from '@/lib/chat-starters';
import { GUIDE_FIRST_STEPS_ANCHOR, guideHomeHref, helpHref } from '@/lib/user-guide/links';

import { StartStep } from '../steps/StartStep';
import { inTour, tourValue, type TourSetting } from './tour-test-kit';

const world = vi.hoisted(() => ({
  said: [] as [string, Record<string, unknown> | undefined][],
}));

vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => true }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) => {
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

const renderStart = (setting: TourSetting = {}) =>
  render(<StartStep />, { wrapper: inTour(setting) });
const stage = () => screen.getByRole('region', { name: 'onboarding.start.stage_label' });
const starter = (id: (typeof CHAT_STARTER_IDS)[number]) =>
  within(stage()).getByRole('button', { name: starterTextKey(id) });
const optionsSaid = (key: string) => world.said.filter(([said]) => said === key).at(-1)?.[1];
const wasSaid = (key: string) => world.said.some(([said]) => said === key);
const listItems = () => screen.queryAllByText(/^dashboard\.checklist\.items\./);

beforeEach(() => {
  world.said = [];
});

describe('the first request', () => {
  it('is chosen among the chat’s own starters', () => {
    renderStart();

    for (const id of CHAT_STARTER_IDS) expect(starter(id)).toBeInTheDocument();
    expect(within(stage()).getAllByRole('button')).toHaveLength(CHAT_STARTER_IDS.length);
  });

  it('is the first one until the person chooses', () => {
    renderStart();

    expect(starter(CHAT_STARTER_IDS[0])).toHaveAttribute('aria-pressed', 'true');
    expect(starter(CHAT_STARTER_IDS[1])).toHaveAttribute('aria-pressed', 'false');
  });

  it('is the one the tour holds: the last button writes it in the chat', () => {
    renderStart({ tour: { starter: 'explain' } });

    expect(starter('explain')).toHaveAttribute('aria-pressed', 'true');
    expect(starter('capabilities')).toHaveAttribute('aria-pressed', 'false');
  });

  it('hands the tour the sentence chosen, and keeps the keyboard', async () => {
    const setStarter = vi.fn();
    renderStart({ tour: { setStarter } });

    await userEvent.click(starter('reminder'));

    expect(setStarter).toHaveBeenCalledExactlyOnceWith('reminder');
    expect(starter('reminder')).toHaveFocus();
  });

  it('greets it with the face of someone who cannot wait', () => {
    renderStart();

    expect(screen.getByTestId('host')).toHaveTextContent('onboarding.start.line');
    expect(screen.getByTestId('host')).toHaveAttribute('data-expression', 'excited');
  });
});

describe('what comes next', () => {
  it('is the home page’s own list, named by its title, with its first steps', () => {
    renderStart();

    expect(optionsSaid('onboarding.start.next')).toEqual({ list: 'dashboard.checklist.title' });
    // The address, the provider and the voice: the list's own order, on an instance that
    // offers them all.
    expect(listItems().map(item => item.textContent)).toEqual([
      'dashboard.checklist.items.home',
      'dashboard.checklist.items.connector',
      'dashboard.checklist.items.voice',
    ]);
  });

  it('leaves out the personality: the person has just chosen it, two steps ago', () => {
    renderStart();

    expect(screen.queryByText('dashboard.checklist.items.personality')).not.toBeInTheDocument();
  });

  it.each([
    [{ dismissed_at: '2026-12-01T00:00:00Z' }],
    [{ celebrated_at: '2026-12-01T00:00:00Z' }],
  ])('names no list to an account that no longer has one (%j)', onboarding_checklist => {
    renderStart({ user: { onboarding_checklist } });

    expect(wasSaid('onboarding.start.next')).toBe(false);
    expect(listItems()).toHaveLength(0);
  });

  it('names the list alone on a narrow frame', () => {
    renderStart({ tour: { narrow: true } });

    expect(optionsSaid('onboarding.start.next')).toEqual({ list: 'dashboard.checklist.title' });
    expect(listItems()).toHaveLength(0);
  });
});

describe('where to learn more', () => {
  it('leaves for the guide’s first steps through the tour’s way out', async () => {
    const tour = tourValue();
    renderStart({ tour });

    await userEvent.click(screen.getByRole('button', { name: /onboarding\.start\.guide\b/ }));

    expect(tour.leave).toHaveBeenCalledExactlyOnceWith(
      guideHomeHref('fr', GUIDE_FIRST_STEPS_ANCHOR)
    );
  });

  it('leaves for the help page through the tour’s way out', async () => {
    const tour = tourValue();
    renderStart({ tour });

    // The help page under the name the header gives it.
    await userEvent.click(screen.getByRole('button', { name: /^navigation\.faq\b/ }));

    expect(tour.leave).toHaveBeenCalledExactlyOnceWith(helpHref('fr'));
  });

  it.each(languages)('names the guide in %s as the guide names itself', lng => {
    const file = resolve(__dirname, `../../../../locales/${lng}/translation.json`);
    const texts = JSON.parse(readFileSync(file, 'utf8')) as {
      onboarding: { start: { guide: string } };
      user_guide: { title: string };
    };

    // The guide's own title is not in this page's catalogue: the tour's copy follows it.
    expect(texts.onboarding.start.guide).toBe(texts.user_guide.title);
  });

  it('says what each holds', () => {
    renderStart();

    expect(screen.getByText('onboarding.start.guide_text')).toBeInTheDocument();
    expect(screen.getByText('onboarding.start.help_text')).toBeInTheDocument();
  });

  it('joins the tour’s busy group: while a way out is on its way, the others refuse', async () => {
    const acts: string[] = [];
    renderStart({
      tour: {
        press: id => {
          acts.push(id);
          return { isLoading: id === 'guide', 'aria-disabled': true, onClick: () => {} };
        },
      },
    });

    expect(acts).toEqual(expect.arrayContaining(['guide', 'help']));
    expect(screen.getByRole('button', { name: /^navigation\.faq\b/ })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
  });
});
