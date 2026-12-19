/**
 * Settings › Feed (ADR-422): each choice saves itself through its own control, the kinds shown
 * are switched one by one in the server's order, and a removed card is put back from its row.
 * The hook's own contract is proven apart (`hooks/__tests__/useFeed.test.tsx`).
 */
import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { renderWithProviders } from '@/__tests__/test-utils';
import type { FeedCard, FeedPreferences } from '@/lib/feed/schemas';

const port = vi.hoisted(() => ({
  preferences: undefined as FeedPreferences | undefined,
  dismissed: [] as FeedCard[],
  dismissedFailed: false,
  saving: null as string | null,
  save: vi.fn(),
  restore: vi.fn(),
}));

// A card put back leaves the list, as the real hook does once the server said so.
vi.mock('@/hooks/useFeedPreferences', async () => {
  const React = await import('react');
  return {
    useFeedPreferences: () => {
      const [cards, setCards] = React.useState(() => port.dismissed);
      return {
        preferences: { data: port.preferences, error: null, refetch: vi.fn() },
        dismissed: port.dismissedFailed
          ? { data: undefined, error: new Error('down'), refetch: vi.fn() }
          : { data: { cards }, error: null, refetch: vi.fn() },
        saving: port.saving,
        restoring: null,
        failed: false,
        save: port.save,
        restore: async (card: FeedCard) => {
          port.restore(card);
          setCards(current => current.filter(other => other !== card));
        },
      };
    },
  };
});

import { FeedSettings } from '../FeedSettings';

function removed(key: string): FeedCard {
  return {
    kind: 'weather',
    item_key: key,
    variant: null,
    occurred_at: null,
    title: '',
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: '2026-12-14T09:00:00Z',
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  port.preferences = {
    refresh_minutes: 60,
    depth_days: 14,
    hidden_kinds: ['tv'],
    seen_at: null,
    grounds: { initiative: 'red', reminder: 'red', discussion: 'blue' },
  };
  port.dismissed = [];
  port.dismissedFailed = false;
  port.saving = null;
});

/** The list of the removed cards, inside its own group. */
function removedList(): HTMLElement {
  return within(screen.getByRole('group', { name: 'feed.settings.dismissed.label' })).getByRole(
    'list'
  );
}

describe('FeedSettings', () => {
  it('saves an interval chosen, and nothing for the one already chosen', async () => {
    const { user } = renderWithProviders(<FeedSettings lng="fr" />);

    await user.click(screen.getByRole('button', { name: /feed\.settings\.refresh\.options\.60/ }));
    expect(port.save).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: /feed\.settings\.refresh\.options\.15/ }));
    expect(port.save).toHaveBeenCalledWith({ refresh_minutes: 15 }, 'refresh');
  });

  it('saves a depth chosen', async () => {
    const { user } = renderWithProviders(<FeedSettings lng="fr" />);

    await user.click(screen.getByRole('button', { name: /feed\.settings\.depth\.options\.30/ }));
    expect(port.save).toHaveBeenCalledWith({ depth_days: 30 }, 'depth');
  });

  it('switches a kind on and off, the hidden ones kept in the server’s order', async () => {
    const { user } = renderWithProviders(<FeedSettings lng="fr" />);

    const shown = screen.getByRole('button', { name: /feed\.kinds\.email/ });
    expect(shown).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /feed\.kinds\.tv/ })).toHaveAttribute(
      'aria-pressed',
      'false'
    );

    await user.click(shown);
    expect(port.save).toHaveBeenCalledWith({ hidden_kinds: ['email', 'tv'] }, 'email');
  });

  it('puts a removed card back from its row, named by its kind when untitled', async () => {
    port.dismissed = [removed('day:2026-12-14:today')];
    const { user } = renderWithProviders(<FeedSettings lng="fr" />);

    const row = within(removedList()).getByText('feed.kinds.weather').closest('li');
    if (!row) throw new Error('the removed card has no row');
    await user.click(within(row).getByRole('button', { name: 'feed.settings.dismissed.restore' }));
    expect(port.restore).toHaveBeenCalledWith(port.dismissed[0]);
  });

  it('offers the colours themselves, each named for assistive technologies, and saves one', async () => {
    const { user } = renderWithProviders(<FeedSettings lng="fr" />);

    await user.click(screen.getByRole('combobox', { name: 'feed.kinds.news' }));
    const green = await screen.findByRole('option', {
      name: 'feed.settings.grounds.options.green',
    });
    // The item IS the colour: its swatch drawn as the cards wear it, no word shown.
    expect(green.querySelector('[data-ground="green"]')).not.toBeNull();
    await user.click(green);

    expect(port.save).toHaveBeenCalledWith({ grounds: { news: 'green' } }, 'ground:news');
  });

  it('says when nothing was removed', () => {
    renderWithProviders(<FeedSettings lng="fr" />);

    expect(screen.getByText('feed.settings.dismissed.empty')).toBeInTheDocument();
  });

  it('says a failed read of the removed cards, never that none was removed', () => {
    port.dismissedFailed = true;
    renderWithProviders(<FeedSettings lng="fr" />);

    expect(screen.getByText('feed.settings.read_failed')).toBeInTheDocument();
    expect(screen.queryByText('feed.settings.dismissed.empty')).toBeNull();
  });

  it('hands the keyboard on as each removed card is put back', async () => {
    port.dismissed = [removed('day:2026-12-14:today'), removed('day:2026-12-14:tomorrow')];
    const restoreBlur = emulateChromeBlur();
    try {
      const { user } = renderWithProviders(<FeedSettings lng="fr" />);
      const putBack = () =>
        within(removedList()).getAllByRole('button', {
          name: 'feed.settings.dismissed.restore',
        });

      await user.click(putBack()[0]);
      await waitFor(() => expect(putBack()).toHaveLength(1));
      await waitFor(() => expect(putBack()[0]).toHaveFocus());

      await user.click(putBack()[0]);
      await waitFor(() => expect(screen.getByText('feed.settings.dismissed.empty')).toHaveFocus());
    } finally {
      restoreBlur();
    }
  });
});
