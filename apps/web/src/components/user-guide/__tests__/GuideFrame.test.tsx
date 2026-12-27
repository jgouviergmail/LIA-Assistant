/** What stays around the chapters: where the reader is, what comes before and after. */

import { describe, expect, it, vi } from 'vitest';

import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import type { GuideChapterCard } from '@/lib/user-guide/view';

import { GuideFrame } from '../GuideFrame';
import { t } from './french';

vi.mock('@/i18n/client', () => import('./french'));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'u1', is_superuser: false } }),
}));
const { route } = vi.hoisted(() => ({ route: { chapter: undefined as string | undefined } }));
vi.mock('next/navigation', () => ({ useParams: () => ({ lng: 'fr', ...route }) }));

const CHAPTERS: readonly GuideChapterCard[] = [
  { id: 'mail', group: 'daily', title: 'Gérer ta boîte', promise: '' },
  { id: 'workboard', group: 'create', title: 'Mener un projet', promise: '' },
  { id: 'look', group: 'yours', title: 'À ton goût', promise: '' },
];

function render(chapter: string | undefined, config: AppConfig | null = null) {
  route.chapter = chapter;
  return renderWithProviders(
    <AppConfigSeedContext value={config}>
      <GuideFrame lng="fr" chapters={CHAPTERS}>
        <p>Le chapitre</p>
      </GuideFrame>
    </AppConfigSeedContext>
  );
}

/** The rail of a wide screen; the phone's fold is closed, and draws nothing. */
const rail = () => within(screen.getByRole('navigation', { name: t('user_guide.rail.label') }));
const pager = () => within(screen.getByRole('navigation', { name: t('user_guide.pager.label') }));

describe('the frame of the guide', () => {
  it('leaves the home alone', () => {
    render(undefined);
    expect(screen.getByText('Le chapitre')).toBeInTheDocument();
    expect(screen.queryByRole('navigation')).not.toBeInTheDocument();
  });

  it('says which chapter is being read, and leads to its neighbours', () => {
    render('workboard');

    const [here] = rail()
      .getAllByRole('link')
      .filter(link => link.getAttribute('aria-current') === 'page');
    expect(here).toHaveTextContent('Mener un projet');
    expect(
      pager()
        .getAllByRole('link')
        .map(link => link.getAttribute('href'))
    ).toEqual(['/fr/dashboard/faq/guide/mail', '/fr/dashboard/faq/guide/look']);
  });

  it('skips a chapter this instance has nothing to show for', () => {
    render('mail', appConfigFixture({ features: { workboard_enabled: false } }));

    expect(rail().queryByText('Mener un projet')).not.toBeInTheDocument();
    expect(pager().getByRole('link')).toHaveAttribute('href', '/fr/dashboard/faq/guide/look');
  });

  it('opens the list of chapters on a phone from its fold', async () => {
    const { user } = render('mail');

    // The rail is hidden by its breakpoint alone, which jsdom does not apply.
    await user.click(screen.getByText(t('user_guide.rail.label'), { selector: 'summary *' }));

    expect(screen.getAllByRole('link', { name: 'À ton goût' })).toHaveLength(2);
  });
});
