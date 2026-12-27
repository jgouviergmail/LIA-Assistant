/**
 * The search of the guide's home, on the words that ship: what stands on the page while
 * the reader looks for something, and what they find again on their way back. Which
 * chapter answers what is `lib/user-guide/__tests__/search*.test.ts`.
 */

import type { ComponentProps } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { guideSearchIndex, searchGuide } from '@/lib/user-guide/search';
import { guideHomeView } from '@/lib/user-guide/view';

import { GuideHome } from '../GuideHome';
import { t } from './french';

vi.mock('@/i18n/client', () => import('./french'));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'u1', is_superuser: false } }),
}));
vi.mock('@/hooks/useCapabilities', () => ({
  useCapabilities: () => ({ nodes: [], error: null }),
}));
// The welcome's portrait loads later: nothing here waits for it.
vi.mock('next/dynamic', () => ({ default: () => () => null }));
vi.mock('next/link', () => ({
  // jsdom follows no link: this one does what it is asked, then stays on the page.
  default: ({
    onClick,
    children,
    href,
    className,
  }: Pick<ComponentProps<'a'>, 'onClick' | 'children' | 'href' | 'className'>) => (
    <a
      href={href}
      className={className}
      onClick={event => {
        onClick?.(event);
        event.preventDefault();
      }}
    >
      {children}
    </a>
  ),
}));

const HOME = '/fr/dashboard/faq/guide';
const view = guideHomeView('fr', key => t(key));
const index = guideSearchIndex(view, { page: () => true, setting: () => true });

/** A text is read with the unbreakable spaces of the page as plain ones; a name is not. */
const plain = (text: string) => text.replace(/\s/g, ' ');

function open(address = HOME) {
  window.history.replaceState(null, '', address);
  return renderWithProviders(<GuideHome lng="fr" view={view} />);
}

const field = () => screen.getByRole('searchbox', { name: t('user_guide.search.label') });
const welcome = () => screen.queryByRole('heading', { name: t('user_guide.hero.title') });
const chapterLinks = () =>
  screen.getAllByRole('link').filter(link => link.getAttribute('href')?.startsWith(`${HOME}/`));

beforeEach(() => window.history.replaceState(null, '', HOME));
afterEach(() => window.history.replaceState(null, '', '/'));

describe('the search of the guide', () => {
  it('puts the answers in place of the tour: the sentence, and where it stands', async () => {
    const { user } = open();
    expect(welcome()).toBeInTheDocument();

    await user.type(field(), 'mot de passe');

    const found = searchGuide(index, 'mot de passe') ?? [];
    const answer = found[0]?.answer;
    expect(answer).toBeTruthy();
    expect(welcome()).not.toBeInTheDocument();
    expect(chapterLinks()).toHaveLength(found.length);
    const [first] = chapterLinks();
    expect(first).toHaveAttribute('href', `${HOME}/${found[0].chapter.id}#${answer?.rubric}`);
    expect(first).toHaveTextContent(plain(answer?.text ?? ''));
    expect(first).toHaveTextContent(t(`user_guide.chapter.${answer?.rubric}`));
    expect(first.querySelector('mark')).not.toBeNull();
    expect(screen.getByRole('status')).toHaveTextContent(
      t('user_guide.search.found', { count: found.length })
    );
  });

  it('keeps the guide in sight while nothing typed can be looked for', async () => {
    const { user } = open();
    await user.type(field(), 'comment');
    expect(welcome()).toBeInTheDocument();
    expect(screen.getByRole('status')).toBeEmptyDOMElement();
  });

  it('says that nothing answers, and hands the words over to LIA', async () => {
    const { user } = open();
    await user.type(field(), 'zzzz');

    expect(chapterLinks()).toEqual([]);
    expect(
      screen.getByText(plain(t('user_guide.search.none', { query: 'zzzz' })))
    ).toBeInTheDocument();
    // The button says the sentence it writes in the chat.
    const ask = screen.getByRole('button', { name: new RegExp(t('user_guide.closing.ask')) });
    expect(ask).toHaveAccessibleName(
      expect.stringContaining(t('user_guide.closing.about', { query: 'zzzz' }))
    );

    // The field's own cross wears the same name; the last one is the empty state's.
    const clear = screen.getAllByRole('button', { name: t('user_guide.search.clear') });
    await user.click(clear[clear.length - 1]);
    expect(field()).toHaveValue('');
    expect(welcome()).toBeInTheDocument();
    // The button left with the answer it cleared: the keyboard is still on the page.
    await waitFor(() => expect(document.body).not.toHaveFocus());
  });

  it('is found again by who comes back from an answer', async () => {
    const visit = open();
    await visit.user.type(field(), 'mot de passe');
    expect(window.location.search).toBe('');
    await visit.user.click(chapterLinks()[0]);
    const left = window.location.pathname + window.location.search;
    expect(left).toContain('?q=');
    visit.unmount();

    const { user } = open(left);
    expect(field()).toHaveValue('mot de passe');
    expect(chapterLinks()).not.toEqual([]);

    // Typing again lets it go: a reload does not bring the old search back.
    await user.type(field(), 's');
    expect(window.location.search).toBe('');
    expect(field()).toHaveValue('mot de passes');
  });

  it('takes nothing from the address of another page', () => {
    open('/fr/dashboard/meetings?q=budget');
    expect(field()).toHaveValue('');
    expect(welcome()).toBeInTheDocument();
  });
});
