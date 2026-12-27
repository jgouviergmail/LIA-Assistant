import type { ReactNode } from 'react';
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { AVATARS_FILM_PARTS } from '@/lib/landing/avatars-film';
import type { AvatarsFilmLabels } from '../AvatarsFilm';
import type { ChapterConfig } from '../chapters-data';

vi.mock('@/i18n', () => ({
  initI18next: async () => ({ t: (key: string) => key }),
}));
vi.mock('../ChapterSection', () => ({
  ChapterSection: ({
    chapter,
    visual,
    catalogExtra,
  }: {
    chapter: ChapterConfig;
    visual: ReactNode;
    catalogExtra?: ReactNode;
  }) => (
    <section id={chapter.anchor} aria-label={chapter.key}>
      {visual}
      {catalogExtra}
    </section>
  ),
}));
vi.mock('../ChapterIllustration', () => ({
  ChapterIllustration: ({ id, lng, alt }: { id: string; lng: string; alt: string }) => (
    <div data-testid={`illustration-${id}`} data-lng={lng} aria-label={alt} />
  ),
}));
vi.mock('../CompanionFilm', () => ({
  CompanionFilm: ({ lng, labels }: { lng: string; labels: { description: string } }) => (
    <div data-testid="companion-film" data-lng={lng} aria-label={labels.description} />
  ),
}));
vi.mock('../AvatarsFilm', () => ({
  AvatarsFilm: ({ labels }: { labels: AvatarsFilmLabels }) => (
    <div
      data-testid="avatars-film"
      aria-label={labels.description}
      data-parts={AVATARS_FILM_PARTS.map(part => labels.parts[part].title).join(' ')}
    />
  ),
}));
vi.mock('../SecurityDetail', () => ({ SecurityDetail: () => <div /> }));
vi.mock('../WorldPlaces', () => ({ WorldPlaces: () => <div data-testid="world-places" /> }));

import { EditorialChapters } from '../EditorialChapters';
import { CHAPTERS, WORLD_CHAPTER_ANCHOR } from '../chapters-data';

describe('EditorialChapters', () => {
  it('opens on the Tools, in their own infographic, and numbers the others after them', async () => {
    render(await EditorialChapters({ lng: 'fr' }));

    const [first] = screen.getAllByRole('region');

    expect(first).toHaveAttribute('id', 'chapter-tools');
    expect(within(first!).getByTestId('illustration-tools')).toBeInTheDocument();
    expect(CHAPTERS[0]?.num).toBe('01');
    // The exchanges follow the tools; the application's two rubrics, « Stay informed » then
    // « Document », come just before personal growth and the World (owner, 2026-12-03).
    expect(CHAPTERS[1]?.id).toBe('act');
    expect(CHAPTERS.find(chapter => chapter.id === 'inform')?.num).toBe('08');
    expect(CHAPTERS.find(chapter => chapter.id === 'document')?.num).toBe('09');
    expect(CHAPTERS.at(-4)?.id).toBe('practice');
    // From LIA's world to its faces (owner, 2026-12-20), then to the desk: the companion
    // closes the chapters (owner, 2026-12-19).
    expect(CHAPTERS.slice(-3).map(({ id, num }) => [id, num])).toEqual([
      ['world', '11'],
      ['avatars', '12'],
      ['companion', '13'],
    ]);
  });

  it('shows each chapter its own infographic, in the page s language, named by its title', async () => {
    render(await EditorialChapters({ lng: 'de' }));

    for (const chapter of CHAPTERS.filter(entry => !entry.film)) {
      const region = screen.getByRole('region', { name: chapter.key });
      const illustration = within(region).getByTestId(`illustration-${chapter.id}`);
      expect(illustration).toHaveAttribute('data-lng', 'de');
      // The translated alternative names the picture; the mocked `t` echoes its key.
      expect(illustration).toHaveAttribute('aria-label', 'landing.chapters.illustration_alt');
    }
  });

  it('shows the companion by its own film, in the page s language, never an infographic', async () => {
    render(await EditorialChapters({ lng: 'es' }));

    const companion = screen.getByRole('region', { name: 'c12' });
    expect(companion).toHaveAttribute('id', 'chapter-companion');
    const film = within(companion).getByTestId('companion-film');
    expect(film).toHaveAttribute('data-lng', 'es');
    expect(film).toHaveAttribute('aria-label', 'landing.chapters.c12.film_description');
    expect(within(companion).queryByTestId('illustration-companion')).toBeNull();
    expect(CHAPTERS.filter(chapter => chapter.film).map(chapter => chapter.id)).toEqual([
      'avatars',
      'companion',
    ]);
  });

  it('shows the avatars by their film, with the words of each of its parts', async () => {
    render(await EditorialChapters({ lng: 'it' }));

    const avatars = screen.getByRole('region', { name: 'c13' });
    expect(avatars).toHaveAttribute('id', 'chapter-avatars');
    const film = within(avatars).getByTestId('avatars-film');
    expect(film).toHaveAttribute('aria-label', 'landing.chapters.c13.film_description');
    expect(film.dataset.parts).toBe(
      AVATARS_FILM_PARTS.map(part => `landing.chapters.c13.parts.${part}.title`).join(' ')
    );
    expect(within(avatars).queryByTestId('companion-film')).toBeNull();
  });

  it('files the detailed tools under their chapter, the overview first', () => {
    const tools = CHAPTERS.find(chapter => chapter.id === 'tools');
    const control = CHAPTERS.find(chapter => chapter.id === 'control');

    expect(tools?.catalog[0]).toBe('workbench');
    expect(control?.catalog).not.toContain('workbench');
  });

  it('keeps the connection relay separate from the World and its place directory', async () => {
    render(await EditorialChapters({ lng: 'fr' }));
    expect(screen.getAllByRole('region')).toHaveLength(CHAPTERS.length);
    const connections = screen.getByRole('region', { name: 'c6' });
    const world = screen.getByRole('region', { name: 'c7' });
    expect(connections).toHaveAttribute('id', 'chapter-connect');
    expect(within(connections).getByTestId('illustration-connect')).toBeInTheDocument();
    expect(within(connections).queryByTestId('world-places')).toBeNull();
    expect(within(connections).getByRole('link')).toHaveAttribute(
      'href',
      `#${WORLD_CHAPTER_ANCHOR}`
    );
    expect(world).toHaveAttribute('id', WORLD_CHAPTER_ANCHOR);
    expect(within(world).getByTestId('illustration-world')).toBeInTheDocument();
    expect(within(world).getByTestId('world-places')).toBeInTheDocument();
    expect(
      connections.compareDocumentPosition(world) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });
});
