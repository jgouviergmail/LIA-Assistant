/**
 * PeerRequestsBlock — incoming (accept/decline/block) and outgoing pending.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';

import { PeerRequestsBlock } from '../PeerRequestsBlock';

const BASE = {
  id: 'conn-1',
  peer_id: 'p1',
  peer_display_name: 'Marie Dupont',
  peer_email_hint: 'm…@g….com',
  // Always null on a request: not yet accepted is not connected (ADR-189).
  peer_email: null,
  status: 'pending' as const,
  requested_at: '2026-07-29T08:00:00Z',
  responded_at: null,
  my_shares: [],
  their_shares: [],
};
const INCOMING = { ...BASE, direction: 'incoming' as const, context_message: 'Salut !' };
const OUTGOING = {
  ...BASE,
  id: 'conn-2',
  direction: 'outgoing' as const,
  context_message: null,
};

function setup(over: Record<string, unknown> = {}) {
  const props = {
    lng: 'fr' as const,
    requests: [INCOMING, OUTGOING],
    mutating: false,
    onRespond: vi.fn().mockResolvedValue(true),
    onBlock: vi.fn().mockResolvedValue(true),
    onResolved: vi.fn(),
    ...over,
  };
  renderWithProviders(<PeerRequestsBlock {...props} />);
  return props;
}

beforeEach(() => vi.clearAllMocks());

describe('PeerRequestsBlock', () => {
  it('renders the empty state', () => {
    setup({ requests: [] });
    expect(screen.getByText('settings.peers.requests.empty')).toBeInTheDocument();
  });

  it('renders incoming with identity, pinned email hint and the context note', () => {
    setup();
    expect(screen.getAllByText('Marie Dupont').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('m…@g….com').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Salut !/)).toBeInTheDocument();
  });

  it('says which request comes from an account an AI runs, before it is accepted', () => {
    setup({
      requests: [
        { ...INCOMING, lived_in_by_a_model: true },
        { ...OUTGOING, lived_in_by_a_model: false },
      ],
    });
    const said = screen.getByText('settings.peers.lived_in_by_a_model');
    const [incoming, outgoing] = screen.getAllByRole('listitem');
    expect(incoming).toContainElement(said);
    expect(outgoing).not.toContainElement(said);
  });

  it('accept and decline call onRespond with the connection id', async () => {
    const props = setup();
    await userEvent.click(screen.getByRole('button', { name: 'settings.peers.requests.accept' }));
    expect(props.onRespond).toHaveBeenCalledWith('conn-1', true);
    await userEvent.click(screen.getByRole('button', { name: 'settings.peers.requests.decline' }));
    expect(props.onRespond).toHaveBeenCalledWith('conn-1', false);
  });

  it('block from an incoming request targets the peer id', async () => {
    const props = setup();
    await userEvent.click(screen.getByRole('button', { name: 'settings.peers.requests.block' }));
    expect(props.onBlock).toHaveBeenCalledWith('p1');
  });

  it('keeps a pending accept focused and refuses a second activation until its outcome', async () => {
    let finish: (ok: boolean) => void = () => {};
    const props = setup({
      onRespond: vi.fn().mockImplementation(
        () =>
          new Promise<boolean>(resolve => {
            finish = resolve;
          })
      ),
    });
    const accept = screen.getByRole('button', { name: 'settings.peers.requests.accept' });
    await userEvent.click(accept);
    expect(accept).toHaveFocus();
    expect(accept).not.toBeDisabled();
    await userEvent.keyboard('{Enter}');
    expect(props.onRespond).toHaveBeenCalledOnce();
    finish(false);
    await waitFor(() => expect(accept).toHaveAttribute('aria-disabled', 'false'));
    expect(props.onResolved).not.toHaveBeenCalled();
    expect(accept).toHaveFocus();
  });

  it('outgoing shows the waiting badge and no accept button', () => {
    setup({ requests: [OUTGOING] });
    expect(screen.getByText('settings.peers.requests.outgoing_badge')).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'settings.peers.requests.accept' })
    ).not.toBeInTheDocument();
  });

  it('keeps actions focusable but refuses activation while mutating', () => {
    setup({ mutating: true });
    expect(screen.getByRole('button', { name: 'settings.peers.requests.accept' })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
    expect(screen.getByRole('button', { name: 'settings.peers.requests.decline' })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
  });
});
