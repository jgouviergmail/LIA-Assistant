/**
 * A broadcast's two actions (lot G), through the real reminders door (only the HTTP
 * client is replaced), the reminders owned by the guide's panel as `TvPanel` owns them:
 * a reminder rings the published lead before the start, sent as its exact instant (the
 * night the clocks go back included), with words in the person's language on their own
 * clock; a broadcast starting within the lead offers none, and a press the page's stepped
 * clock let through too late is said, never armed in the past; a reminder on its way
 * survives the dialog closing and is never asked twice; what is set is said in place of
 * the button, the person's zone named when it is not the guide's, and the button hands the
 * keyboard on as it leaves; a failure is said and the button stays; the calendar receives
 * the event on the person's clock.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import type { ApplicationHandoff } from '@/lib/workbench/handoff';
import type { TvBroadcast } from '@/types/media';
import { broadcast } from './fixtures';

const { post, toastError, handOff, auth, stub } = vi.hoisted(() => ({
  post: vi.fn(),
  toastError: vi.fn(),
  handOff: vi.fn(),
  auth: { user: { id: 'owner-1', timezone: 'Europe/Paris' } },
  stub: {
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key}${JSON.stringify(options)}` : key,
    i18n: { language: 'fr', changeLanguage: () => undefined, getResourceBundle: () => ({}) },
  },
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { ...original.default, post } };
});
vi.mock('react-i18next', () => ({
  useTranslation: () => stub,
  Trans: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock('sonner', () => ({ toast: { error: toastError, success: vi.fn() } }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => auth }));
vi.mock('@/hooks/useHandoff', () => ({
  useHandoffNavigation: () => (handoff: ApplicationHandoff) => handOff(handoff),
}));

import { TvBroadcastActions } from '../TvBroadcastActions';
import { reminderInstant, useBroadcastReminders } from '../use-broadcast-reminders';

/** 19:55 UTC: 20:55 in Paris, 14:55 in Montréal (both on winter time on that day). */
const FILM = broadcast({
  title: 'Le Grand Film',
  start_at: '2026-11-28T19:55:00+00:00',
  stop_at: '2026-11-28T21:55:00+00:00',
});
const START = Date.parse(FILM.start_at);
const MINUTE = 60_000;

interface HarnessProps {
  open?: boolean;
  film?: TvBroadcast;
  lead?: number | null;
  nowMs?: number;
  guideZone?: string | null;
}

/** The guide's panel in small: the reminders outlive the dialog's actions. */
function Harness({
  open = true,
  film = FILM,
  lead = 5,
  nowMs = START - 60 * MINUTE,
  guideZone = 'Europe/Paris',
}: HarnessProps) {
  const reminders = useBroadcastReminders(lead, nowMs);
  const ref = { channel: film.channel_id, start: film.start_at };
  return open ? (
    <TvBroadcastActions
      broadcast={film}
      channelName="Arte"
      description="Un homme revient dans la ville de son enfance."
      guideZone={guideZone}
      lead={reminders.lead}
      nowMs={reminders.nowMs}
      personZone={reminders.zone}
      remindedAt={reminders.remindedAt(ref)}
      busy={reminders.busy(ref)}
      onRemind={() => void reminders.remind(ref, film, 'Arte')}
    />
  ) : null;
}

const remindButton = () => screen.queryByRole('button', { name: 'media.tv.reminder.remind' });

beforeEach(() => {
  // The page's world is the hour before the film, the Harness's own clock: on the real one,
  // every reminder of this fixed broadcast read as late once its evening had passed (CI,
  // 2026-11-28 at 22:47 UTC). A test needing another instant sets it after this.
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(START - 60 * MINUTE);
  post.mockReset();
  toastError.mockReset();
  handOff.mockReset();
  auth.user.timezone = 'Europe/Paris';
  post.mockImplementation((_endpoint: string, body: { trigger_at: string }) =>
    Promise.resolve({ id: 'r1', trigger_at: body.trigger_at, content: body })
  );
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the reminder', () => {
  it("rings the lead before the start, sent as its instant, in the person's words", async () => {
    const { user } = renderWithProviders(<Harness />);

    await user.click(remindButton()!);

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    const [endpoint, body] = post.mock.calls[0];
    expect(endpoint).toBe('/reminders');
    const content =
      'media.tv.reminder.content{"title":"Le Grand Film","channel":"Arte","time":"20:55"}';
    expect(body).toEqual({
      content,
      original_message: content,
      trigger_at: '2026-11-28T19:50:00.000Z',
    });
  });

  it("writes its hour on the person's own clock, not the guide's", async () => {
    auth.user.timezone = 'America/Montreal';
    const { user } = renderWithProviders(<Harness />);

    await user.click(remindButton()!);

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toMatchObject({
      trigger_at: '2026-11-28T19:50:00.000Z',
      content: expect.stringContaining('"time":"14:55"'),
    });
  });

  it('names the one instant the night the clocks go back, never one of two wall times', async () => {
    // 01:35 UTC on 25 October 2026 is the SECOND 02:35 in Paris: its reminder is 01:30 UTC.
    const night = broadcast({
      start_at: '2026-10-25T01:35:00+00:00',
      stop_at: '2026-10-25T03:00:00+00:00',
    });
    const at = Date.parse(night.start_at);
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(at - 60 * MINUTE);
    const { user } = renderWithProviders(<Harness film={night} nowMs={at - 60 * MINUTE} />);

    await user.click(remindButton()!);

    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toMatchObject({ trigger_at: '2026-10-25T01:30:00.000Z' });
    expect(reminderInstant(night.start_at, 5)).toBe(at - 5 * MINUTE);
  });

  it('is offered for no broadcast starting within the lead, nor before the lead is read', () => {
    const { rerender } = renderWithProviders(<Harness nowMs={START - 3 * MINUTE} />);
    expect(remindButton()).toBeNull();
    expect(screen.getByRole('button', { name: 'media.tv.calendar.add' })).toBeInTheDocument();

    rerender(<Harness lead={null} />);
    expect(remindButton()).toBeNull();
  });

  it("says a press the page's stepped clock let through too late, and arms nothing", async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(START - 2 * MINUTE);
    // The page's clock, stepped, still reads the broadcast as far enough away.
    const { user } = renderWithProviders(<Harness nowMs={START - 30 * MINUTE} />);

    await user.click(remindButton()!);

    expect(toastError).toHaveBeenCalledWith('media.tv.reminder.too_late');
    expect(post).not.toHaveBeenCalled();
  });

  it('survives the dialog closing while it is on its way, and is never asked twice', async () => {
    let answer: () => void = () => undefined;
    post.mockImplementationOnce(
      (_endpoint: string, body: { trigger_at: string }) =>
        new Promise(resolve => {
          answer = () => resolve({ id: 'r1', trigger_at: body.trigger_at, content: body });
        })
    );
    const { user, rerender } = renderWithProviders(<Harness />);
    await user.click(remindButton()!);
    await user.click(remindButton()!);

    rerender(<Harness open={false} />);
    answer();
    rerender(<Harness open />);

    expect(
      await screen.findByText('media.tv.reminder.set{"time":"20:50","minutes":5}')
    ).toBeInTheDocument();
    expect(remindButton()).toBeNull();
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('says a reminder set to ring as the programme starts, never « 0 min before »', async () => {
    const { user } = renderWithProviders(<Harness lead={0} />);

    await user.click(remindButton()!);

    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(
        'media.tv.reminder.set_at_start{"time":"20:55"}'
      )
    );
    // It rings at the start itself: the instant asked of the reminders is the broadcast's.
    expect(post.mock.calls[0][1]).toMatchObject({ trigger_at: '2026-11-28T19:55:00.000Z' });
  });

  it('says what was set in place of the button, which hands the keyboard on', async () => {
    const restoreBlur = emulateChromeBlur();
    try {
      const { user } = renderWithProviders(
        <Dialog open>
          <DialogContent>
            <DialogTitle>Broadcast</DialogTitle>
            <DialogDescription>Programme details</DialogDescription>
            <Harness />
          </DialogContent>
        </Dialog>
      );
      await user.click(remindButton()!);
      await waitFor(() =>
        expect(screen.getByRole('status')).toHaveTextContent(
          'media.tv.reminder.set{"time":"20:50","minutes":5}'
        )
      );
      expect(remindButton()).toBeNull();
      await waitFor(() =>
        expect(screen.getByRole('button', { name: 'media.tv.calendar.add' })).toHaveFocus()
      );
    } finally {
      restoreBlur();
    }
  });

  it("names the person's zone when it is not the guide's", async () => {
    auth.user.timezone = 'America/Montreal';
    const { user } = renderWithProviders(<Harness />);

    await user.click(remindButton()!);

    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent(/^media\.tv\.reminder\.set_zone/)
    );
    expect(screen.getByRole('status')).toHaveTextContent('"time":"14:50"');
  });

  it('says a reminder that could not be set, the button staying', async () => {
    post.mockRejectedValueOnce(new Error('down'));
    const { user } = renderWithProviders(<Harness />);

    await user.click(remindButton()!);

    await waitFor(() => expect(toastError).toHaveBeenCalledWith('media.tv.reminder.failed'));
    expect(remindButton()).toBeInTheDocument();
  });
});

describe('the calendar', () => {
  it("hands the event to the calendar's editor on the person's clock", async () => {
    const { user } = renderWithProviders(<Harness />);

    await user.click(screen.getByRole('button', { name: 'media.tv.calendar.add' }));

    expect(post).not.toHaveBeenCalled();
    expect(handOff).toHaveBeenCalledWith({
      kind: 'event',
      summary: 'Le Grand Film',
      description: 'Un homme revient dans la ville de son enfance.',
      proposal: {
        summary: 'Le Grand Film',
        start_date: '2026-11-28',
        start_time: '20:55',
        end_date: '2026-11-28',
        end_time: '22:55',
        all_day: false,
        location: 'Arte',
        description: 'Un homme revient dans la ville de son enfance.',
        attendees: [],
        repeat: 'none',
        conference: false,
      },
    });
  });
});
