/**
 * The feed's visit (ADR-422 amendment 2026-12-17), as the person moves: the frame's way back in
 * the card's destination, the page's own taking its place while the item the card opened is
 * shown, the point offered once on the feed, the visit ended anywhere else and for another
 * account, and nothing at all outside the dashboard.
 */
import { screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders } from '@/__tests__/test-utils';
import { returnPoint } from '@/lib/feed/return';
import type { FeedCard } from '@/lib/feed/schemas';

const nav = vi.hoisted(() => ({ pathname: '/en/dashboard/feed', search: '', user: 'u-1' }));

vi.mock('next/navigation', () => ({
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(nav.search),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn(), prefetch: vi.fn() }),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: nav.user } }) }));

import {
  FeedVisitProvider,
  useFeedArrivalReturn,
  useFeedReturning,
  useFeedVisitLeave,
} from '../FeedVisit';
import { FeedReturnControl } from '../FeedReturnControl';

const CARD: FeedCard = {
  kind: 'event',
  item_key: 'e1',
  variant: null,
  occurred_at: null,
  title: 'Dentist',
  excerpt: null,
  facts: [],
  illustration: null,
  links: [],
  cost: null,
  target: null,
  added_at: '2026-12-17T08:00:00Z',
};

function Leaver({ href }: { href: string }) {
  const leave = useFeedVisitLeave();
  const point = returnPoint({
    card: CARD,
    shown: [CARD],
    offset: 120,
    kind: null,
    query: '',
    seenAt: null,
    href,
  });
  return (
    <button type="button" onClick={() => point && leave?.(point)}>
      leave
    </button>
  );
}

function OwnBack() {
  const back = useFeedArrivalReturn();
  return back ? <a href={back.href}>own {back.label}</a> : null;
}

function Returning() {
  const returning = useFeedReturning();
  return returning ? (
    <button type="button" onClick={returning.consume}>
      back to {returning.point.anchors[0]}
    </button>
  ) : null;
}

function Page({ href, own = false }: { href: string; own?: boolean }) {
  return (
    <FeedVisitProvider lng="en">
      <FeedReturnControl />
      <Leaver href={href} />
      {own ? <OwnBack /> : null}
      <Returning />
    </FeedVisitProvider>
  );
}

function frameLink() {
  return screen.queryByRole('link', { name: 'feed.return.label' });
}

beforeEach(() => {
  nav.pathname = '/en/dashboard/feed';
  nav.search = '';
  nav.user = 'u-1';
});

describe('the feed’s visit', () => {
  it('offers the way back in the card’s destination, and none on the feed itself', async () => {
    const { user, rerender } = renderWithProviders(<Page href="/en/dashboard/weather" />);
    await user.click(screen.getByRole('button', { name: 'leave' }));
    expect(frameLink()).toBeNull();

    nav.pathname = '/en/dashboard/weather';
    rerender(<Page href="/en/dashboard/weather" />);

    expect(frameLink()).toHaveAttribute('href', '/en/dashboard/feed');
  });

  it('lets the page’s own way back stand alone while the item the card opened is shown', async () => {
    const href = '/en/dashboard/tools/calendar?day=2026-12-17&event=e1';
    const { user, rerender } = renderWithProviders(<Page href={href} own />);
    await user.click(screen.getByRole('button', { name: 'leave' }));

    nav.pathname = '/en/dashboard/tools/calendar';
    nav.search = 'day=2026-12-17&event=e1&view=week';
    rerender(<Page href={href} own />);
    expect(screen.getByRole('link', { name: 'own feed.return.label' })).toBeInTheDocument();
    expect(frameLink()).toBeNull();

    // The item closed: the page's way back is its own again, the frame's comes back.
    nav.search = 'day=2026-12-17';
    rerender(<Page href={href} own />);
    expect(screen.queryByRole('link', { name: 'own feed.return.label' })).toBeNull();
    expect(frameLink()).toBeInTheDocument();
  });

  it('offers the card on the feed once the person is back, then forgets it', async () => {
    const { user, rerender } = renderWithProviders(<Page href="/en/dashboard/weather" />);
    await user.click(screen.getByRole('button', { name: 'leave' }));
    nav.pathname = '/en/dashboard/weather';
    rerender(<Page href="/en/dashboard/weather" />);

    nav.pathname = '/en/dashboard/feed';
    rerender(<Page href="/en/dashboard/weather" />);
    await user.click(screen.getByRole('button', { name: 'back to event:e1' }));

    expect(screen.queryByRole('button', { name: /back to/ })).toBeNull();
  });

  it('ends the visit anywhere else, for good', async () => {
    const { user, rerender } = renderWithProviders(<Page href="/en/dashboard/weather" />);
    await user.click(screen.getByRole('button', { name: 'leave' }));
    nav.pathname = '/en/dashboard/weather';
    rerender(<Page href="/en/dashboard/weather" />);

    nav.pathname = '/en/dashboard/chat';
    rerender(<Page href="/en/dashboard/weather" />);
    expect(frameLink()).toBeNull();
    nav.pathname = '/en/dashboard/weather';
    rerender(<Page href="/en/dashboard/weather" />);
    expect(frameLink()).toBeNull();
  });

  it('starts over for another account', async () => {
    const { user, rerender } = renderWithProviders(<Page href="/en/dashboard/weather" />);
    await user.click(screen.getByRole('button', { name: 'leave' }));
    nav.pathname = '/en/dashboard/weather';
    rerender(<Page href="/en/dashboard/weather" />);
    expect(frameLink()).toBeInTheDocument();

    nav.user = 'u-2';
    rerender(<Page href="/en/dashboard/weather" />);
    expect(frameLink()).toBeNull();
  });

  it('answers nothing outside the dashboard', () => {
    nav.pathname = '/en/dashboard/weather';
    renderWithProviders(
      <>
        <FeedReturnControl />
        <OwnBack />
      </>
    );

    expect(screen.queryByRole('link')).toBeNull();
  });
});
