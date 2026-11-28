import { beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { RAGSpace, RAGSpaceListResponse } from '@/types/rag-spaces';

const { get, patch, remove, auth, media } = vi.hoisted(() => ({
  get: vi.fn(),
  patch: vi.fn(),
  remove: vi.fn(),
  auth: { user: { id: 'owner' } },
  // A phone: every media query matches, and the list's filters fold.
  media: { phone: false },
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => auth }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => media.phone }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, patch, delete: remove },
}));
import { SpacesManager } from '../SpacesManager';

const empty: RAGSpaceListResponse = { spaces: [], total: 0 };
const space = (overrides: Partial<RAGSpace> = {}): RAGSpace => ({
  id: 'space-1',
  name: 'Research',
  description: null,
  is_active: false,
  is_favorite: false,
  kind: null,
  document_count: 0,
  ready_document_count: 0,
  total_size: 0,
  created_at: '2026-11-01T12:00:00Z',
  updated_at: '2026-11-01T12:00:00Z',
  ...overrides,
});
beforeEach(() => {
  vi.resetAllMocks();
  auth.user = { id: 'owner' };
  media.phone = false;
  get.mockResolvedValue(empty);
});

describe('knowledge-space filtering in both native doors', () => {
  it('combines active and managed filters and toggles both off', async () => {
    const activeManaged = space({
      id: 'active',
      name: 'Active managed',
      kind: 'bookmarks',
      is_active: true,
    });
    get.mockResolvedValue({
      spaces: [
        activeManaged,
        space({ name: 'Paused managed', kind: 'bookmarks' }),
        space({ id: 'personal', name: 'Active personal', is_active: true }),
      ],
      total: 3,
    });
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    await screen.findByText('Paused managed');
    await user.click(screen.getByRole('button', { name: 'spaces.list.only_active' }));
    expect(screen.queryByText('Paused managed')).not.toBeInTheDocument();
    expect(screen.getByText('Active personal')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'spaces.managed.hint' }));
    expect(screen.queryByText('Active personal')).not.toBeInTheDocument();
    expect(screen.getByText('Active managed')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'spaces.list.only_active' }));
    await user.click(screen.getByRole('button', { name: 'spaces.managed.hint' }));
    expect(screen.getByText('Paused managed')).toBeInTheDocument();
    expect(screen.getByText('Active personal')).toBeInTheDocument();
  });

  it.each(['page', 'section'] as const)(
    'keeps the managed filter and query when a favorite moves bands in %s',
    async variant => {
      let managed = space({ kind: 'bookmarks', name: 'Saved answers' });
      const personal = space({ id: 'personal', name: 'Personal' });
      get.mockImplementation(async () => ({ spaces: [managed, personal], total: 2 }));
      patch.mockImplementation(async (_path: string, payload: { is_favorite: boolean }) => {
        managed = { ...managed, is_favorite: payload.is_favorite };
        return managed;
      });
      const { user } = renderWithProviders(<SpacesManager variant={variant} />);
      await screen.findByText('Saved answers');
      await user.click(screen.getByRole('button', { name: 'spaces.managed.hint' }));
      expect(screen.queryByText('Personal')).not.toBeInTheDocument();
      await user.type(screen.getByRole('searchbox'), 'saved');
      await waitFor(() =>
        expect(get).toHaveBeenLastCalledWith(
          '/rag-spaces',
          expect.objectContaining({ params: expect.objectContaining({ q: 'saved' }) })
        )
      );
      const star = await screen.findByRole('button', { name: 'spaces.favorite_add' });
      star.focus();
      await user.keyboard(' ');
      const favorites = await screen.findByRole('region', { name: 'spaces.favorites_title' });
      expect(within(favorites).getByText('Saved answers')).toBeInTheDocument();
      expect(patch).toHaveBeenCalledWith('/rag-spaces/space-1', { is_favorite: true }, undefined);
      expect(screen.getByRole('searchbox')).toHaveValue('saved');
      expect(screen.getByRole('button', { name: 'spaces.managed.hint' })).toHaveAttribute(
        'aria-pressed',
        'true'
      );
      await waitFor(() =>
        expect(screen.getByRole('button', { name: 'spaces.favorite_remove' })).toHaveFocus()
      );
      await user.keyboard(' ');
      await waitFor(() =>
        expect(
          screen.queryByRole('region', { name: 'spaces.favorites_title' })
        ).not.toBeInTheDocument()
      );
      expect(
        within(screen.getByRole('region', { name: 'spaces.others_title' })).getByText(
          'Saved answers'
        )
      ).toBeInTheDocument();
    }
  );

  it('keeps the confirmed preference and reports a failed favorite write', async () => {
    const { toast } = await import('sonner');
    const notify = vi.spyOn(toast, 'error');
    get.mockResolvedValue({ spaces: [space()], total: 1 });
    patch.mockRejectedValue(new Error('offline'));
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    await user.click(await screen.findByRole('button', { name: 'spaces.favorite_add' }));
    await waitFor(() => expect(notify).toHaveBeenCalledWith('spaces.favorite_error'));
    expect(screen.getByRole('button', { name: 'spaces.favorite_add' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
    expect(
      screen.queryByRole('region', { name: 'spaces.favorites_title' })
    ).not.toBeInTheDocument();
    notify.mockRestore();
  });
  it.each(['page', 'section'] as const)(
    'keeps filters usable with no matches in %s',
    async variant => {
      const { user } = renderWithProviders(<SpacesManager variant={variant} />);
      const search = screen.getByRole('searchbox', { name: 'spaces.list.search_name' });
      await user.selectOptions(
        screen.getByRole('combobox', { name: 'spaces.list.field' }),
        'filename'
      );
      await user.type(search, 'été');
      await waitFor(() =>
        expect(get).toHaveBeenLastCalledWith(
          '/rag-spaces',
          expect.objectContaining({
            params: { q: 'été', field: 'filename', sort: 'name' },
          })
        )
      );
      expect(await screen.findByText('spaces.list.no_matches')).toBeInTheDocument();
      await user.click(screen.getByRole('button', { name: 'spaces.list.clear' }));
      await waitFor(() => expect(screen.getByRole('searchbox')).toHaveValue(''));
      expect(await screen.findByText('spaces.empty_title')).toBeInTheDocument();
    }
  );

  it('states a failed read and lets the person retry without claiming an empty collection', async () => {
    get.mockRejectedValueOnce(new Error('offline'));
    const { user } = renderWithProviders(<SpacesManager variant="section" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('spaces.list.load_error');
    expect(screen.queryByText('spaces.empty_title')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('spaces.empty_title')).toBeInTheDocument();
  });

  it('clears search and pending forms when the account changes', async () => {
    const view = renderWithProviders(<SpacesManager variant="page" />);
    await view.user.type(screen.getByRole('searchbox'), 'private');
    auth.user = { id: 'another-owner' };
    view.rerender(<SpacesManager variant="page" />);
    expect(screen.getByRole('searchbox')).toHaveValue('');
    expect(await screen.findByText('spaces.empty_title')).toBeInTheDocument();
  });
});

/** A list whose toggle flips the stored space, like the server does. */
function toggleableSpaces(initial: RAGSpace[]) {
  let spaces = initial;
  patch.mockImplementation(async (path: string) => {
    const id = path.split('/')[2];
    spaces = spaces.map(item => (item.id === id ? { ...item, is_active: !item.is_active } : item));
    return { id, is_active: spaces.find(item => item.id === id)?.is_active ?? false };
  });
  return () => ({ spaces, total: spaces.length });
}

describe('a space switched in the list is re-read in place (owner report 2026-11-26)', () => {
  it.each(['page', 'section'] as const)(
    'keeps the card, its switch and the focus while the list is re-read in %s',
    async variant => {
      const current = toggleableSpaces([space()]);
      const reread = Promise.withResolvers<void>();
      let reads = 0;
      get.mockImplementation(async () => {
        reads += 1;
        if (reads > 1) await reread.promise;
        return current();
      });
      const { user } = renderWithProviders(<SpacesManager variant={variant} />);
      const toggle = await screen.findByRole('switch', { name: 'spaces.activate' });
      toggle.focus();
      await user.keyboard(' ');

      // The confirmed answer shows at once; the re-read for the server's order is held.
      await waitFor(() => expect(toggle).toHaveAttribute('aria-checked', 'true'));
      await waitFor(() => expect(reads).toBe(2));
      expect(screen.getByRole('switch')).toBe(toggle);
      expect(toggle).toHaveFocus();
      expect(screen.getByText('Research')).toBeInTheDocument();
      expect(screen.getByRole('list')).toHaveAttribute('aria-busy', 'true');

      reread.resolve();
      await waitFor(() => expect(screen.getByRole('list')).not.toHaveAttribute('aria-busy'));
      expect(screen.getByRole('switch')).toBe(toggle);
      expect(toggle).toHaveFocus();
      expect(toggle).toHaveAttribute('aria-checked', 'true');
    }
  );

  it('marks only the switch whose change is being saved as busy', async () => {
    toggleableSpaces([space({ id: 'a', name: 'Alpha' }), space({ id: 'b', name: 'Beta' })]);
    get.mockResolvedValue({
      spaces: [space({ id: 'a', name: 'Alpha' }), space({ id: 'b', name: 'Beta' })],
      total: 2,
    });
    const saved = Promise.withResolvers<void>();
    const answer = patch.getMockImplementation();
    patch.mockImplementation(async (...args: unknown[]) => {
      await saved.promise;
      return answer?.(...args);
    });
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    await screen.findByText('Beta');
    const [alpha, beta] = screen.getAllByRole('switch');
    alpha.focus();
    await user.keyboard(' ');
    expect(alpha).toHaveAttribute('aria-busy', 'true');
    expect(beta).not.toHaveAttribute('aria-busy');
    expect(beta).not.toHaveAttribute('aria-disabled', 'true');
    saved.resolve();
    await waitFor(() => expect(alpha).not.toHaveAttribute('aria-busy'));
  });

  it('hands the focus to the next space when a deactivated one leaves the active view', async () => {
    const current = toggleableSpaces([
      space({ id: 'a', name: 'Alpha', is_active: true }),
      space({ id: 'b', name: 'Beta', is_active: true }),
    ]);
    get.mockImplementation(async () => current());
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    await screen.findByText('Beta');
    await user.click(screen.getByRole('button', { name: 'spaces.list.only_active' }));
    const [alpha, beta] = screen.getAllByRole('switch');
    alpha.focus();
    await user.keyboard(' ');
    await waitFor(() => expect(screen.queryByText('Alpha')).not.toBeInTheDocument());
    await waitFor(() => expect(beta).toHaveFocus());
  });

  it('hands the focus to the active filter when the last active space leaves the view', async () => {
    const current = toggleableSpaces([space({ id: 'a', name: 'Alpha', is_active: true })]);
    get.mockImplementation(async () => current());
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    await screen.findByText('Alpha');
    const onlyActive = screen.getByRole('button', { name: 'spaces.list.only_active' });
    await user.click(onlyActive);
    screen.getByRole('switch').focus();
    await user.keyboard(' ');
    await waitFor(() => expect(screen.queryByText('Alpha')).not.toBeInTheDocument());
    await waitFor(() => expect(onlyActive).toHaveFocus());
  });

  it('on a phone, hands the focus to clearing the filters, never to the search', async () => {
    media.phone = true;
    const current = toggleableSpaces([space({ id: 'a', name: 'Alpha', is_active: true })]);
    get.mockImplementation(async () => current());
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    await screen.findByText('Alpha');
    // The « Active » chip lives in the filters' fold, closed again once chosen.
    const fold = screen.getByText('common.filters');
    await user.click(fold);
    await user.click(screen.getByRole('button', { name: 'spaces.list.only_active' }));
    await user.click(fold);
    expect(screen.queryByRole('button', { name: 'spaces.list.only_active' })).toBeNull();
    screen.getByRole('switch').focus();
    await user.keyboard(' ');

    await waitFor(() => expect(screen.queryByText('Alpha')).not.toBeInTheDocument());
    // A focus in the search would raise a phone's keyboard.
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'spaces.list.clear' })).toHaveFocus()
    );
    expect(screen.getByRole('searchbox')).not.toHaveFocus();
  });

  it('says a failed toggle and leaves the switch on the state the server holds', async () => {
    const { toast } = await import('sonner');
    const notify = vi.spyOn(toast, 'error');
    get.mockResolvedValue({ spaces: [space()], total: 1 });
    patch.mockRejectedValue(new Error('offline'));
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    const toggle = await screen.findByRole('switch', { name: 'spaces.activate' });
    toggle.focus();
    await user.keyboard(' ');
    await waitFor(() => expect(notify).toHaveBeenCalledWith('spaces.toggle_error'));
    expect(toggle).toHaveAttribute('aria-checked', 'false');
    expect(toggle).not.toHaveAttribute('aria-busy');
    expect(toggle).toHaveFocus();
    notify.mockRestore();
  });

  it('hands the focus to the next card once a deleted space leaves the list', async () => {
    let stored = [space({ id: 'a', name: 'Alpha' }), space({ id: 'b', name: 'Beta' })];
    get.mockImplementation(async () => ({ spaces: stored, total: stored.length }));
    remove.mockImplementation(async (path: string) => {
      stored = stored.filter(item => path !== `/rag-spaces/${item.id}`);
    });
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    await screen.findByText('Beta');
    const [alphaCard, betaCard] = screen.getAllByRole('link');
    await user.click(within(alphaCard).getAllByRole('button', { name: 'common.delete' })[0]);
    const dialog = await screen.findByRole('alertdialog');
    await user.click(within(dialog).getByRole('button', { name: 'common.delete' }));
    await waitFor(() => expect(screen.queryByText('Alpha')).not.toBeInTheDocument());
    await waitFor(() => expect(betaCard).toHaveFocus());
  });

  it('keeps a favorite star focusable while its preference is saved', async () => {
    const saved = Promise.withResolvers<void>();
    let stored = space();
    get.mockImplementation(async () => ({ spaces: [stored], total: 1 }));
    patch.mockImplementation(async () => {
      await saved.promise;
      stored = { ...stored, is_favorite: true };
      return stored;
    });
    const { user } = renderWithProviders(<SpacesManager variant="page" />);
    const star = await screen.findByRole('button', { name: 'spaces.favorite_add' });
    star.focus();
    await user.keyboard(' ');
    expect(star).toHaveFocus();
    expect(star).not.toBeDisabled();
    expect(star).toHaveAttribute('aria-busy', 'true');
    await user.keyboard(' ');
    expect(patch).toHaveBeenCalledTimes(1);
    saved.resolve();
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'spaces.favorite_remove' })).toHaveFocus()
    );
  });
});
