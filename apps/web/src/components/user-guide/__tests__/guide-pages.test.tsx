/**
 * The guide that ships: its home and every one of its chapters, drawn from the
 * real words. Nothing here quotes a sentence, so editing one changes no test.
 */

import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { GUIDE_CHAPTER_IDS } from '@/lib/user-guide/chapters';
import { guideChapterView, guideHomeView, type GuideRubricId } from '@/lib/user-guide/view';

import { GuideChapter } from '../GuideChapter';
import { GuideEntryCard } from '../GuideEntryCard';
import { GuideHome } from '../GuideHome';
import { t } from './french';

vi.mock('@/i18n/client', () => import('./french'));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'u1', is_superuser: false } }),
}));
vi.mock('@/hooks/useCapabilities', () => ({
  useCapabilities: () => ({ nodes: [], error: null }),
}));
vi.mock('@/components/psyche/SelectedCompanionPortrait', () => ({
  SelectedCompanionPortrait: () => null,
}));

const translate = (key: string) => t(key);

const RUBRICS: readonly GuideRubricId[] = ['cases', 'steps', 'settings', 'tips'];

/** Where the links of the page lead, an anchor of the page itself apart. */
const hrefs = () => screen.getAllByRole('link').map(link => link.getAttribute('href') ?? '');

describe('the guide', () => {
  it('opens from the help page on places its home really has', () => {
    const entry = renderWithProviders(<GuideEntryCard lng="fr" t={t} />);
    const targets = hrefs();
    entry.unmount();

    const { container } = renderWithProviders(
      <GuideHome lng="fr" view={guideHomeView('fr', translate)} />
    );
    const anchors = [...targets, ...hrefs()]
      .filter(href => href.startsWith('#') || href.startsWith('/fr/dashboard/faq/guide#'))
      .map(href => href.slice(href.indexOf('#') + 1));
    expect(anchors.length).toBeGreaterThan(0);
    expect(anchors.filter(id => !container.querySelector(`[id="${id}"]`))).toEqual([]);
  });

  it('presents every chapter on its home', () => {
    renderWithProviders(<GuideHome lng="fr" view={guideHomeView('fr', translate)} />);
    const chapters = GUIDE_CHAPTER_IDS.map(id => `/fr/dashboard/faq/guide/${id}`);
    expect(hrefs()).toEqual(expect.arrayContaining(chapters));
  });

  it.each(GUIDE_CHAPTER_IDS)('draws the chapter %s, every word of its scene included', id => {
    const view = guideChapterView('fr', id, translate);
    const { container } = renderWithProviders(<GuideChapter lng="fr" view={view} />);

    expect(screen.getByRole('heading', { level: 1, name: view.title })).toBeInTheDocument();
    const stage = container.querySelector('.guide-scene');
    const unseen = Object.values(view.scene)
      .flat()
      .filter(words => !stage?.textContent.includes(words));
    expect(unseen).toEqual([]);
    // A chapter always leads somewhere: a page to open, or its first setting.
    expect(hrefs().some(href => href.startsWith('/fr/dashboard/'))).toBe(true);

    // « On this page » lists every rubric drawn, in its order, and no other.
    const outline = within(screen.getByRole('navigation', { name: t('user_guide.outline') }));
    const drawn = Array.from(container.querySelectorAll('section[id]'), section => section.id);
    expect(drawn.length).toBeGreaterThan(1);
    expect(outline.getAllByRole('link').map(link => link.getAttribute('href'))).toEqual(
      drawn.map(rubric => `#${rubric}`)
    );
    // The search leads to a rubric by its anchor (`GuideSearchResults`).
    const said = RUBRICS.filter(rubric => view[rubric].length > 0);
    expect(drawn).toEqual(expect.arrayContaining([...said]));
  });
});
