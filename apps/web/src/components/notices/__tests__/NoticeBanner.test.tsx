/**
 * The notice banner (ADR-406): what the person sees of their unread notifications, and
 * what each press does — read, browse, open where it was written, postpone a reminder,
 * mark one or all as read — with a failure said, never hidden.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { push, location, get, post, toastError, toastSuccess } = vi.hoisted(() => ({
  push: vi.fn(),
  location: { pathname: '/fr/dashboard' },
  get: vi.fn(),
  post: vi.fn(),
  toastError: vi.fn(),
  toastSuccess: vi.fn(),
}));
vi.mock('next/navigation', () => ({
  usePathname: () => location.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock('@/hooks/useLocalizedRouter', () => ({ useLocalizedRouter: () => ({ push }) }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner', timezone: 'UTC' } }) }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, post },
}));
vi.mock('sonner', () => ({ toast: { error: toastError, success: toastSuccess, info: vi.fn() } }));

import { NoticeBanner, type NoticeBannerProps } from '@/components/notices/NoticeBanner';
import { resetDiscussionJumpForTests, takeDiscussionJump } from '@/lib/discussion-jump';
import { IconStyleContext } from '@/lib/icon-style-context';
import type { Notice, NoticePage } from '@/types/notifications';

const MAIN = 'c0000000-0000-4000-8000-000000000001';

function chatNotice(id: string, overrides: Partial<Notice> = {}): Notice {
  return {
    id,
    event: 'reminder',
    created_at: '2026-12-07T10:00:00Z',
    preview: `Words of ${id}`,
    preview_truncated: false,
    sensitive: false,
    target: {
      kind: 'chat',
      conversation_id: MAIN,
      main: true,
      message_id: `m-${id}`,
      message_created_at: '2026-12-07T10:00:00.000Z',
    },
    snooze: null,
    ...overrides,
  };
}

function smsNotice(id: string): Notice {
  return chatNotice(id, {
    event: 'sms',
    preview: null,
    target: { kind: 'sms', message_id: `sms-${id}` },
  });
}

function page(items: Notice[], total = items.length): NoticePage {
  return { items, total, as_of: '2026-12-07T10:05:00Z' };
}

function props(overrides: Partial<NoticeBannerProps> = {}): NoticeBannerProps {
  return {
    lng: 'fr',
    page: page([chatNotice('n1'), chatNotice('n2')]),
    smsOffered: true,
    dismiss: vi.fn(async () => true),
    dismissAll: vi.fn(async () => true),
    say: vi.fn(),
    ...overrides,
  };
}

/** The row's first button: the one that folds and unfolds the banner. */
function toggle() {
  return within(screen.getByRole('region', { name: 'notices.region' })).getAllByRole('button')[0];
}

beforeEach(() => {
  vi.clearAllMocks();
  get.mockReset();
  post.mockReset();
  location.pathname = '/fr/dashboard';
  resetDiscussionJumpForTests();
});

describe('folded', () => {
  it('shows the newest notice and the exact number still unread', () => {
    render(<NoticeBanner {...props({ page: page([chatNotice('n1'), chatNotice('n2')], 5) })} />);

    expect(toggle()).toHaveAttribute('aria-expanded', 'false');
    expect(toggle()).toHaveTextContent('Words of n1');
    expect(screen.getByText('5')).toBeInTheDocument();
  });

  it('marks the shown notice as read and says how many are left', async () => {
    const given = props({ page: page([chatNotice('n1'), chatNotice('n2')], 5) });
    render(<NoticeBanner {...given} />);

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'notices.dismiss' })));

    expect(given.dismiss).toHaveBeenCalledWith(expect.objectContaining({ id: 'n1' }));
    expect(given.say).toHaveBeenCalledWith('notices.dismissed_remaining');
  });

  it('says the last one was read', async () => {
    const given = props({ page: page([chatNotice('n1')]) });
    render(<NoticeBanner {...given} />);

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'notices.dismiss' })));

    expect(given.say).toHaveBeenCalledWith('notices.dismissed_last');
  });

  it('says a refused dismissal, and claims nothing', async () => {
    const given = props({ dismiss: vi.fn(async () => false) });
    render(<NoticeBanner {...given} />);

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'notices.dismiss' })));

    expect(toastError).toHaveBeenCalledWith('notices.dismiss_failed');
    expect(given.say).not.toHaveBeenCalled();
  });

  it('keeps a private subject neutral until the person unfolds it', () => {
    render(<NoticeBanner {...props({ page: page([chatNotice('n1', { sensitive: true })]) })} />);

    expect(toggle()).toHaveTextContent('notices.sensitive');
    expect(toggle()).not.toHaveTextContent('Words of n1');

    fireEvent.click(toggle());

    expect(screen.getByText('Words of n1')).toBeInTheDocument();
  });

  it('draws a notice of an event this build does not know, rather than breaking every page', () => {
    // What a server deployed after this page was loaded may send.
    const fromNewerServer: Notice = JSON.parse(
      JSON.stringify({ ...chatNotice('n1'), event: 'future_event' })
    );
    render(<NoticeBanner {...props({ page: page([fromNewerServer]) })} />);

    expect(toggle()).toHaveTextContent('notices.event_fallback');
    expect(toggle()).toHaveTextContent('Words of n1');
  });
});

describe('unfolded', () => {
  it('reads the notice whole and browses the others', () => {
    render(<NoticeBanner {...props({ page: page([chatNotice('n1'), chatNotice('n2')], 7) })} />);

    fireEvent.click(toggle());

    expect(toggle()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Words of n1')).toBeInTheDocument();
    expect(screen.getByText('notices.position')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'notices.previous' })).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'notices.next' }));

    expect(screen.getByText('Words of n2')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'notices.next' })).toBeDisabled();
  });

  it('keeps the notice being read while a newer one arrives', () => {
    const given = props({ page: page([chatNotice('n1'), chatNotice('n2')]) });
    const view = render(<NoticeBanner {...given} />);
    fireEvent.click(toggle());
    fireEvent.click(screen.getByRole('button', { name: 'notices.next' }));

    view.rerender(
      <NoticeBanner
        {...given}
        page={page([chatNotice('n0'), chatNotice('n1'), chatNotice('n2')])}
      />
    );

    expect(screen.getByText('Words of n2')).toBeInTheDocument();
  });

  it('folds again on another page', () => {
    const given = props();
    const view = render(<NoticeBanner {...given} />);
    fireEvent.click(toggle());

    location.pathname = '/fr/dashboard/settings';
    view.rerender(<NoticeBanner {...given} />);

    expect(toggle()).toHaveAttribute('aria-expanded', 'false');
  });

  it('opens a message of Main where it was written, and lets the notice go', async () => {
    const given = props();
    render(<NoticeBanner {...given} />);
    fireEvent.click(toggle());

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'notices.open' })));

    expect(push).toHaveBeenCalledWith('/dashboard/chat');
    expect(takeDiscussionJump(MAIN)).toEqual({
      conversationId: MAIN,
      createdAt: '2026-12-07T10:00:00.000Z',
      term: '',
    });
    expect(given.dismiss).toHaveBeenCalledWith(expect.objectContaining({ id: 'n1' }));
    // Opening is not announced as a dismissal: the person is on their way to the message.
    expect(given.say).not.toHaveBeenCalled();
  });

  it('opens an annex by its id', async () => {
    const annex = chatNotice('n1', {
      target: {
        kind: 'chat',
        conversation_id: 'annex-1',
        main: false,
        message_id: 'm-n1',
        message_created_at: '2026-12-07T10:00:00.000Z',
      },
    });
    render(<NoticeBanner {...props({ page: page([annex]) })} />);
    fireEvent.click(toggle());

    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'notices.open' })));

    expect(push).toHaveBeenCalledWith('/dashboard/chat?conversation=annex-1');
  });

  it('marks all as read and says it', async () => {
    const given = props();
    render(<NoticeBanner {...given} />);
    fireEvent.click(toggle());

    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'notices.dismiss_all' }))
    );

    expect(given.dismissAll).toHaveBeenCalledTimes(1);
    expect(given.say).toHaveBeenCalledWith('notices.dismissed_all');
  });

  it('leads to every alert', () => {
    render(<NoticeBanner {...props()} />);
    fireEvent.click(toggle());

    expect(screen.getByRole('link', { name: 'notices.history' })).toHaveAttribute(
      'href',
      '/fr/dashboard/notifications'
    );
  });
});

describe('a received SMS', () => {
  it('is read with its sender, and opens in the SMS page', async () => {
    get.mockResolvedValue({ id: 'sms-n1', display_name: 'Alex', body: 'On se voit à 18 h ?' });
    render(<NoticeBanner {...props({ page: page([smsNotice('n1')]) })} />);

    await waitFor(() => expect(toggle()).toHaveTextContent('On se voit à 18 h ?'));
    expect(get).toHaveBeenCalledWith('/sms/sms-n1', expect.anything());
    expect(toggle()).toHaveTextContent('Alex');

    fireEvent.click(toggle());
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'notices.open' })));

    expect(push).toHaveBeenCalledWith('/dashboard/sms?message=sms-n1');
  });

  it('still says an SMS arrived when it cannot be read', async () => {
    get.mockRejectedValue(new Error('gone'));
    render(<NoticeBanner {...props({ page: page([smsNotice('n1')]) })} />);

    await waitFor(() => expect(get).toHaveBeenCalled());

    expect(toggle()).toHaveTextContent('sms.new_received');
  });

  it('offers no « open » and reads nothing once the instance closed the SMS', () => {
    render(<NoticeBanner {...props({ page: page([smsNotice('n1')]), smsOffered: false })} />);
    fireEvent.click(toggle());

    expect(screen.queryByRole('button', { name: 'notices.open' })).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalled();
  });
});

describe('a reminder that rang', () => {
  const ringing = chatNotice('n1', {
    snooze: { firing_id: 'f1', until: '2026-12-07T12:00:00Z', short_minutes: 10 },
  });

  it('is postponed by the toast’s short delay, then lets the notice go', async () => {
    post.mockResolvedValue({
      outcome: 'snoozed',
      snoozed_until: '2026-12-07T10:15:00Z',
      next_occurrence_at: null,
    });
    const given = props({ page: page([ringing, chatNotice('n2')]) });
    render(<NoticeBanner {...given} />);
    fireEvent.click(toggle());

    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'reminders.firing.in_minutes' }))
    );

    expect(post).toHaveBeenCalledWith(
      '/reminders/firings/f1/snooze',
      { choice: 'short', surface: 'chat' },
      undefined
    );
    await waitFor(() =>
      expect(given.dismiss).toHaveBeenCalledWith(expect.objectContaining({ id: 'n1' }))
    );
    expect(toastSuccess).toHaveBeenCalledWith('reminders.firing.snoozed');
  });

  it('stays when it could no longer be postponed', async () => {
    post.mockResolvedValue({ outcome: 'expired', snoozed_until: null, next_occurrence_at: null });
    const given = props({ page: page([ringing]) });
    render(<NoticeBanner {...given} />);
    fireEvent.click(toggle());

    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'reminders.firing.in_minutes' }))
    );

    expect(post).toHaveBeenCalledTimes(1);
    expect(given.dismiss).not.toHaveBeenCalled();
  });

  it('offers no « later » to a notice that is no reminder', () => {
    render(<NoticeBanner {...props()} />);
    fireEvent.click(toggle());

    expect(
      screen.queryByRole('button', { name: 'reminders.firing.in_minutes' })
    ).not.toBeInTheDocument();
  });
});

describe('its glyphs', () => {
  it('take the mustard’s words colour whatever the icon style, folded and unfolded', () => {
    // A filled, coloured surface draws its glyphs in its label colour (`MonochromeIcons`):
    // Fluent's blue check on the mustard measured under the non-text contrast floor.
    const { container } = render(
      <IconStyleContext.Provider value="fluent">
        <NoticeBanner {...props()} />
      </IconStyleContext.Provider>
    );
    fireEvent.click(toggle());

    const styles = Array.from(container.querySelectorAll('svg[data-icon-style]'), icon =>
      icon.getAttribute('data-icon-style')
    );
    expect(styles.length).toBeGreaterThan(3);
    expect(new Set(styles)).toEqual(new Set(['lucide']));
  });
});
