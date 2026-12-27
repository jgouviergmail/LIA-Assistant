/**
 * PeerDiscoveryBlock — exact-name search + connection request (spec §5.1).
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';

import { PeerDiscoveryBlock } from '../PeerDiscoveryBlock';

const MATCH = {
  peer_id: 'p1',
  display_name: 'Marie Dupont',
  email_hint: 'm…@g….com',
  relationship: 'none' as const,
};

function setup(over: Record<string, unknown> = {}) {
  const props = {
    lng: 'fr' as const,
    mutating: false,
    search: vi.fn().mockResolvedValue([MATCH]),
    onSendRequest: vi.fn().mockResolvedValue(true),
    ...over,
  };
  renderWithProviders(<PeerDiscoveryBlock {...props} />);
  return props;
}

beforeEach(() => vi.clearAllMocks());

describe('PeerDiscoveryBlock', () => {
  it('searches on form submit with the typed name', async () => {
    const props = setup();
    const input = screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' });
    await userEvent.type(input, 'Marie Dupont');
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    expect(props.search).toHaveBeenCalledWith('Marie Dupont');
    await waitFor(() => expect(screen.getByText('Marie Dupont')).toBeInTheDocument());
    expect(screen.getByText('m…@g….com')).toBeInTheDocument();
  });

  it('says which account found is run by an AI, before a request leaves', async () => {
    setup({
      search: vi.fn().mockResolvedValue([
        { ...MATCH, lived_in_by_a_model: false },
        { ...MATCH, peer_id: 'p2', email_hint: 'n…@g….com', lived_in_by_a_model: true },
      ]),
    });
    await userEvent.type(
      screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' }),
      'Marie Dupont'
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    const said = await screen.findByText('settings.peers.lived_in_by_a_model');
    const [person, model] = screen.getAllByRole('listitem');
    expect(person).not.toContainElement(said);
    expect(model).toContainElement(said);
  });

  it('retains submit focus and refuses duplicate searches while the first response is pending', async () => {
    let resolve: (matches: (typeof MATCH)[]) => void = () => {};
    const props = setup({
      search: vi.fn().mockImplementation(
        () =>
          new Promise<(typeof MATCH)[]>(done => {
            resolve = done;
          })
      ),
    });
    await userEvent.type(
      screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' }),
      'Marie Dupont'
    );
    const submit = screen.getByRole('button', { name: 'settings.peers.discovery.search_button' });
    await userEvent.click(submit);
    expect(submit).toHaveFocus();
    expect(submit).not.toBeDisabled();
    expect(submit).toHaveAttribute('aria-disabled', 'true');
    await userEvent.keyboard('{Enter}');
    expect(props.search).toHaveBeenCalledOnce();
    resolve([MATCH]);
    await waitFor(() => expect(screen.getByText('Marie Dupont')).toBeVisible());
    expect(submit).toHaveFocus();
  });

  it('forwards an email address verbatim, without deciding anything itself', async () => {
    // Bloc B: one box, two kinds of identity — the branch belongs to the
    // backend (`looks_like_email`), so this component must not pre-parse.
    const props = setup();
    const input = screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' });
    await userEvent.type(input, '  Marie.Dupont@Gmail.com  ');
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    expect(props.search).toHaveBeenCalledWith('Marie.Dupont@Gmail.com');
  });

  it('accepts a plain name in the same box — no browser-side email validation', () => {
    setup();
    const input = screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' });
    // type="email" would make the browser refuse "Marie Dupont" before submit.
    expect(input).not.toHaveAttribute('type', 'email');
  });

  it('does not search on an empty submit', async () => {
    const props = setup();
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    expect(props.search).not.toHaveBeenCalled();
  });

  it('shows the no-results state after an unmatched search', async () => {
    const props = setup({ search: vi.fn().mockResolvedValue([]) });
    const input = screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' });
    await userEvent.type(input, 'Personne Inconnue');
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    expect(props.search).toHaveBeenCalled();
    await waitFor(() =>
      expect(screen.getByText('settings.peers.discovery.no_results')).toBeInTheDocument()
    );
  });

  it('sends the request with the optional context message', async () => {
    const props = setup();
    await userEvent.type(
      screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' }),
      'Marie Dupont'
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    await waitFor(() => screen.getByText('Marie Dupont'));
    await userEvent.type(
      screen.getByRole('textbox', { name: 'settings.peers.discovery.context_label' }),
      'Salut, c’est papa'
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.request_button' })
    );
    expect(props.onSendRequest).toHaveBeenCalledWith('p1', 'Salut, c’est papa');
  });

  it.each([
    ['pending', 'settings.peers.discovery.status_pending'],
    ['connected', 'settings.peers.discovery.status_connected'],
  ] as const)(
    'shows a status badge instead of the request button when already %s',
    async (relationship, badgeKey) => {
      const props = setup({
        search: vi.fn().mockResolvedValue([{ ...MATCH, relationship }]),
      });
      await userEvent.type(
        screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' }),
        'Marie Dupont'
      );
      await userEvent.click(
        screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
      );
      await waitFor(() => screen.getByText('Marie Dupont'));
      expect(screen.getByText(badgeKey)).toBeInTheDocument();
      expect(
        screen.queryByRole('button', { name: 'settings.peers.discovery.request_button' })
      ).not.toBeInTheDocument();
      expect(props.onSendRequest).not.toHaveBeenCalled();
    }
  );

  it('does not run a search while another peer mutation is in flight', async () => {
    const props = setup({ mutating: true });
    await userEvent.type(
      screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' }),
      'Marie Dupont'
    );
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    expect(props.search).not.toHaveBeenCalled();
  });

  it('serializes request and discovery so a request cannot erase a newly submitted draft', async () => {
    let finish: (ok: boolean) => void = () => {};
    const props = setup({
      onSendRequest: vi.fn().mockImplementation(
        () =>
          new Promise<boolean>(resolve => {
            finish = resolve;
          })
      ),
    });
    const input = screen.getByRole('textbox', { name: 'settings.peers.discovery.search_label' });
    await userEvent.type(input, 'Marie Dupont{Enter}');
    const send = await screen.findByRole('button', {
      name: 'settings.peers.discovery.request_button',
    });
    await userEvent.click(send);
    expect(send).toHaveFocus();
    expect(send).not.toBeDisabled();
    expect(input).toHaveAttribute('readonly');
    await userEvent.click(
      screen.getByRole('button', { name: 'settings.peers.discovery.search_button' })
    );
    expect(props.search).toHaveBeenCalledOnce();
    finish(true);
    await waitFor(() => expect(input).toHaveValue(''));
    expect(input).toHaveFocus();
  });
});
