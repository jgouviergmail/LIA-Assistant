/**
 * The home page's first screen (owner's direction of 2026-12-19): the owner's title, its first
 * line turning through what LIA keeps track of, BIP reacting to each word, and the ways in.
 *
 * The rotation is decoration: the heading's accessible name is one stable sentence, the
 * turning words are hidden from assistive technology, and a visitor who asked for less motion
 * (system preference or the site's pause) keeps the first word.
 */

import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../HeroCompanion', () => ({
  HeroCompanion: ({ expression }: { expression: string }) => (
    <div data-testid="hero-companion" data-expression={expression} />
  ),
}));
vi.mock('@/components/landing/video/PresentationButton', () => ({
  PresentationButton: ({ label }: { label: string }) => <button type="button">{label}</button>,
}));

import { HomeHero } from '../HomeHero';

const TITLE =
  'Tes proches, tes promesses, tes projets, ta journée : LIA garde le fil. Tu gardes la main.';

function mockMotion({ reduced }: { reduced: boolean }) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: reduced && query.includes('prefers-reduced-motion'),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }))
  );
}

beforeEach(() => {
  vi.useFakeTimers();
  // The demo state is read on mount; an unanswered read keeps the way in visible.
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise(() => undefined))
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.motion;
});

describe('HomeHero', () => {
  it('keeps one stable accessible title while the first line turns', async () => {
    mockMotion({ reduced: false });
    render(await HomeHero({ lng: 'fr' }));

    const heading = screen.getByRole('heading', { level: 1 });
    expect(heading).toHaveAccessibleName(TITLE);
    expect(screen.getByTestId('hero-rotating-word')).toHaveTextContent('Tes proches.');
    expect(screen.getByTestId('hero-rotating-word')).toHaveAttribute('aria-hidden', 'true');

    act(() => {
      vi.advanceTimersByTime(3_000);
    });

    expect(screen.getByTestId('hero-rotating-word')).toHaveTextContent('Tes promesses.');
    expect(heading).toHaveAccessibleName(TITLE);
  });

  it("draws its three lines as the title's own first children, for the beat's turns", async () => {
    // While the film plays with its sound, the stylesheet beats the title's first three
    // children in turn (`.cosmos-hero-title > span:nth-child(1..3)`): a wrapper around the
    // lines made the whole title beat as one block, one beat in three (measured 2026-12-21).
    mockMotion({ reduced: false });
    render(await HomeHero({ lng: 'fr' }));

    const children = Array.from(screen.getByRole('heading', { level: 1 }).children);
    expect(children.slice(0, 3).map(child => child.textContent)).toEqual([
      'Tes proches.',
      'LIA garde le fil.',
      'Tu gardes la main.',
    ]);
    for (const line of children.slice(0, 3)) expect(line).toHaveAttribute('aria-hidden', 'true');
    expect(children[0]).toBe(screen.getByTestId('hero-rotating-word'));
    expect(children.slice(3).map(child => child.textContent)).toEqual([TITLE]);
  });

  it('lets BIP change expression with each word', async () => {
    mockMotion({ reduced: false });
    render(await HomeHero({ lng: 'fr' }));

    expect(screen.getByTestId('hero-companion')).toHaveAttribute('data-expression', 'tender');
    act(() => {
      vi.advanceTimersByTime(3_000);
    });
    // « Tes promesses » : attentive, never `focused`, whose brows read as a frown on BIP 3D
    // (seen on the dev screenshots of 2026-12-20).
    expect(screen.getByTestId('hero-companion')).toHaveAttribute('data-expression', 'attentive');
  });

  it('keeps the first word for a visitor who asked for less motion', async () => {
    mockMotion({ reduced: true });
    render(await HomeHero({ lng: 'fr' }));

    act(() => {
      vi.advanceTimersByTime(9_000);
    });

    expect(screen.getByTestId('hero-rotating-word')).toHaveTextContent('Tes proches.');
  });

  it('keeps the first word while the site animations are paused', async () => {
    mockMotion({ reduced: false });
    document.documentElement.dataset.motion = 'paused';
    render(await HomeHero({ lng: 'fr' }));

    act(() => {
      vi.advanceTimersByTime(9_000);
    });

    expect(screen.getByTestId('hero-rotating-word')).toHaveTextContent('Tes proches.');
  });

  it('offers the demo, the installation and the film', async () => {
    mockMotion({ reduced: false });
    render(await HomeHero({ lng: 'fr' }));

    expect(screen.getByRole('link', { name: 'Voir LIA en action' })).toHaveAttribute(
      'href',
      '/demo'
    );
    expect(screen.getByRole('link', { name: 'Installer LIA' })).toHaveAttribute(
      'href',
      'https://github.com/jgouviergmail/LIA-Assistant#quick-start'
    );
    expect(screen.getByRole('button', { name: 'Le film (3 min)' })).toBeInTheDocument();
    // The kicker is split in parts (a phone puts each on its own line): read it whole.
    expect(
      screen.getByText('Assistant IA personnel', { exact: false }).closest('p')
    ).toHaveTextContent('Assistant IA personnel · libre et gratuit');
  });
});
