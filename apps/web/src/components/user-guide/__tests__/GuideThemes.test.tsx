/** The list of chapters, gathered by family. */

import { describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import type { GuidePage } from '@/lib/user-guide/chapters';
import type { GuideChapterCard } from '@/lib/user-guide/view';

import { GuideThemes } from '../GuideThemes';
import { t } from './french';

vi.mock('@/i18n/client', () => import('./french'));

const CHAPTERS: readonly GuideChapterCard[] = [
  { id: 'mail', group: 'daily', title: 'Gérer ta boîte', promise: 'Trouver et répondre.' },
  { id: 'workboard', group: 'create', title: 'Mener un projet', promise: 'Avancer pas à pas.' },
];

function render(closed: readonly GuidePage[] = []) {
  return renderWithProviders(
    <GuideThemes
      lng="fr"
      chapters={CHAPTERS}
      offer={{ page: page => !closed.includes(page), setting: () => true }}
    />
  );
}

const MAIL = '/fr/dashboard/faq/guide/mail';
const WORKBOARD = '/fr/dashboard/faq/guide/workboard';

describe('the chapters of the guide', () => {
  it('stand under their family, and a family without a chapter is not named', () => {
    render();

    const daily = screen.getByRole('region', { name: t('user_guide.groups.daily.title') });
    expect(within(daily).getByRole('link')).toHaveAttribute('href', MAIL);
    const create = screen.getByRole('region', { name: t('user_guide.groups.create.title') });
    expect(within(create).getByRole('link')).toHaveAttribute('href', WORKBOARD);
    expect(screen.queryByText(t('user_guide.groups.yours.title'))).not.toBeInTheDocument();
  });

  it('leave with what the instance does not offer', () => {
    render(['workboard']);
    expect(screen.getAllByRole('link').map(link => link.getAttribute('href'))).toEqual([MAIL]);
  });
});
