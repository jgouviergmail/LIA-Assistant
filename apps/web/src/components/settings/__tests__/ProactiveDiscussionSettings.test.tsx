/**
 * The discussions section reads what the server publishes.
 *
 * The source catalogue rides every settings read, and the page validates the
 * whole answer against closed lists of its own: one source the server
 * publishes and the page does not know left the section on its failure
 * message, without a single control, behind a 200. The lists are held to the
 * server's by `apps/api/tests/unit/test_web_closed_lists_guard.py`; this file
 * holds what the person sees on either side of that line.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

const { get, useAuth, trackAnswerRefusal } = vi.hoisted(() => ({
  get: vi.fn(),
  useAuth: vi.fn(),
  trackAnswerRefusal: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/product-telemetry', () => ({ trackAnswerRefusal }));
vi.mock('@/lib/api-client', async original => ({
  ...(await original<typeof import('@/lib/api-client')>()),
  default: { get, patch: vi.fn(), post: vi.fn() },
}));

import { act, renderWithProviders, screen } from '@/__tests__/test-utils';
import { ProactiveDiscussionSettings } from '../ProactiveDiscussionSettings';
import type { DiscussionSettings } from '@/types/proactive-discussions';

/** A settings answer whose catalogue carries the two workspace sources. */
const settings: DiscussionSettings = {
  policy: {
    enabled: false,
    start_hour: 9,
    end_hour: 20,
    timezone: 'UTC',
    daily_max: 2,
    sources: ['focus'],
    sensitive_topics: [],
    forbidden_topics: [],
    paused_until: null,
    revision: 3,
  },
  sources: [
    { key: 'portrait', operations: ['recent'], indivisible: true, dependencies: [] },
    { key: 'focus', operations: ['recent'], indivisible: true, dependencies: [] },
    { key: 'theatre', operations: ['recent'], indivisible: true, dependencies: [] },
  ],
  producer_enabled: true,
  budget_configured: true,
  pause_hours: 24,
};

function unfold(title: string) {
  const details = screen.getByText(title, { selector: 'summary span' }).closest('details');
  if (!details) throw new Error(`no fold ${title}`);
  act(() => {
    details.open = true;
    details.dispatchEvent(new Event('toggle'));
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  useAuth.mockReturnValue({ user: { id: 'owner-a' } });
});

describe('ProactiveDiscussionSettings', () => {
  it('shows its controls for a catalogue that carries the workspace sources', async () => {
    get.mockResolvedValue(settings);
    renderWithProviders(<ProactiveDiscussionSettings lng="fr" />);

    expect(await screen.findByRole('switch', { name: 'discussions.enable' })).not.toBeChecked();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    unfold('discussions.sources_title');
    expect(await screen.findByRole('switch', { name: 'discussions.sources.focus' })).toBeChecked();
    expect(screen.getByRole('switch', { name: 'discussions.sources.theatre' })).not.toBeChecked();
  });

  it('says so, and offers to read again, when it cannot read the answer', async () => {
    // A source outside the vocabulary: the whole answer is refused, never half shown.
    const unreadable: unknown = {
      ...settings,
      sources: [{ key: 'not_a_source', operations: ['recent'], indivisible: false }],
    };
    get.mockResolvedValue(unreadable);
    renderWithProviders(<ProactiveDiscussionSettings lng="fr" />);

    // A read that failed is said as a read: no operation was attempted.
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('discussions.settings_read_error');
    expect(alert).not.toHaveTextContent('discussions.operation_unconfirmed');
    expect(screen.getByRole('button', { name: 'common.retry' })).toBeInTheDocument();
    expect(screen.queryByRole('switch', { name: 'discussions.enable' })).not.toBeInTheDocument();
    // The server answered 200: this report is the only trace of what the person sees.
    expect(trackAnswerRefusal).toHaveBeenCalledExactlyOnceWith(
      'GET',
      '/proactive-discussions/settings',
      'invalid_value'
    );
  });
});
