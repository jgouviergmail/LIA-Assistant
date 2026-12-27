/**
 * SignalStep — LIA does not only speak when it is written to.
 *
 * What the step shows is what THIS instance sends, under the names the
 * application gives it, with the verdicts the chat really offers. And the
 * notifications have one door, the application's own prompt, whose words are
 * the only ones said about them.
 */
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { noticeEventLabelKey } from '@/lib/notifications/events';

import { SignalStep } from '../steps/SignalStep';
import { inTour, type TourSetting } from './tour-test-kit';

interface PromptProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSuccess?: (token: string) => void;
}

const world = vi.hoisted(() => ({
  reduced: true,
  fetch: vi.fn(),
  fcm: { isSupported: true, isConfigured: true, permissionStatus: 'default' as string },
  prompt: null as PromptProps | null,
  realPrompt: false,
}));

vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => world.reduced }));
vi.mock('@/hooks/useFCMToken', () => ({ useFCMToken: () => world.fcm }));
// The application's prompt has its own tests: here it is the door, and what it says back.
// Plain by default; a real dialogue of the application where a test follows the keyboard
// through it, since a dialogue opened over another is what moves the focus about.
vi.mock('@/components/notifications/NotificationPrompt', async () => {
  const ui = await import('@/components/ui/dialog');
  return {
    NotificationPrompt: (props: PromptProps) => {
      world.prompt = props;
      if (!world.realPrompt)
        return props.open ? <div role="dialog" aria-label="the application’s prompt" /> : null;
      return (
        <ui.Dialog open={props.open} onOpenChange={props.onOpenChange}>
          <ui.DialogContent>
            <ui.DialogTitle>the application’s prompt</ui.DialogTitle>
            <ui.DialogDescription>what is true of this device</ui.DialogDescription>
            <button type="button" onClick={() => props.onOpenChange(false)}>
              not now
            </button>
            <button
              type="button"
              onClick={() => {
                // The prompt's own order on a success: it says so, then closes.
                props.onSuccess?.('token');
                props.onOpenChange(false);
              }}
            >
              enrol
            </button>
          </ui.DialogContent>
        </ui.Dialog>
      );
    },
  };
});
vi.mock('../TourHost', () => ({
  TourHost: ({ line, expression }: { line: string; expression: string }) => (
    <p data-testid="host" data-expression={expression}>
      {line}
    </p>
  ),
}));

const renderSignal = (setting: TourSetting = {}) =>
  render(<SignalStep />, { wrapper: inTour(setting) });

const host = () => screen.getByTestId('host');
const notice = (event: string) => {
  const item = screen.getByText(noticeEventLabelKey(event)).closest('li');
  if (!item) throw new Error(`no notice for ${event}`);
  return item;
};
const enable = () => screen.queryByRole('button', { name: 'notifications.enable_button' });

beforeEach(() => {
  world.reduced = true;
  world.fcm = { isSupported: true, isConfigured: true, permissionStatus: 'default' };
  world.prompt = null;
  world.realPrompt = false;
  world.fetch.mockReset();
  vi.stubGlobal('fetch', world.fetch);
});

afterEach(() => vi.unstubAllGlobals());

describe('the notices of a day', () => {
  it('names each one as the application names its kind of message', () => {
    renderSignal();

    for (const event of ['heartbeat', 'interest', 'reminder'])
      expect(
        within(notice(event)).getByText(`onboarding.signal.${event}_text`)
      ).toBeInTheDocument();
    // What LIA says it does is the sum of what this instance sends: one sentence per kind.
    expect(screen.getByText(/onboarding\.signal\.lede_reminders/)).toHaveTextContent(
      'onboarding.signal.lede_reminders onboarding.signal.lede_initiatives onboarding.signal.lede_interests'
    );
  });

  it('shows only the kinds this instance sends, and promises nothing of the others', () => {
    renderSignal({ capabilities: { heartbeat: false, interests: false } });

    expect(screen.queryByText(noticeEventLabelKey('heartbeat'))).not.toBeInTheDocument();
    expect(screen.queryByText(noticeEventLabelKey('interest'))).not.toBeInTheDocument();
    expect(notice('reminder')).toBeInTheDocument();
    expect(screen.getByText('onboarding.signal.lede_reminders')).toBeInTheDocument();
    expect(screen.queryByText(/lede_initiatives|lede_interests/)).not.toBeInTheDocument();
    // No verdict to give, no initiative to switch on: neither sentence is drawn.
    expect(screen.queryByText('onboarding.signal.hint')).not.toBeInTheDocument();
    expect(screen.queryByText(/onboarding\.signal\.settings_hint/)).not.toBeInTheDocument();
  });

  it('speaks of initiatives, and of where they are switched on, only where the instance offers them', () => {
    renderSignal({ capabilities: { heartbeat: false } });

    expect(screen.queryByText(/onboarding\.signal\.settings_hint/)).not.toBeInTheDocument();
    expect(screen.queryByText(/lede_initiatives/)).not.toBeInTheDocument();
    expect(screen.getByText(/onboarding\.signal\.lede_reminders/)).toHaveTextContent(
      'onboarding.signal.lede_reminders onboarding.signal.lede_interests'
    );
  });

  it('speaks of the subjects the person follows only where the instance offers them', () => {
    renderSignal({ capabilities: { interests: false } });

    expect(screen.queryByText(/lede_interests/)).not.toBeInTheDocument();
    expect(screen.getByText(/onboarding\.signal\.settings_hint/)).toBeInTheDocument();
    expect(screen.getByText(/onboarding\.signal\.lede_reminders/)).toHaveTextContent(
      'onboarding.signal.lede_reminders onboarding.signal.lede_initiatives'
    );
  });
});

describe('a verdict on a notice', () => {
  it('is offered as the chat offers it: two on an initiative, three on an interest, none on a reminder', () => {
    renderSignal();

    expect(within(notice('heartbeat')).getAllByRole('button')).toHaveLength(2);
    expect(within(notice('interest')).getAllByRole('button')).toHaveLength(3);
    expect(within(notice('reminder')).queryAllByRole('button')).toHaveLength(0);
    expect(
      within(notice('interest')).getByRole('button', { name: 'interests.feedback.block' })
    ).toBeInTheDocument();
  });

  it('is final, keeps the keyboard, and is answered in the application’s words', async () => {
    renderSignal();
    const dislike = within(notice('heartbeat')).getByRole('button', {
      name: 'heartbeat.feedback.dislike',
    });
    const like = within(notice('heartbeat')).getByRole('button', {
      name: 'heartbeat.feedback.like',
    });

    await userEvent.click(dislike);

    expect(
      within(notice('heartbeat')).getByText('heartbeat.feedback.disliked')
    ).toBeInTheDocument();
    expect(dislike).toHaveAttribute('aria-pressed', 'true');
    expect(dislike).toHaveFocus();
    expect(like).toHaveAttribute('aria-disabled', 'true');

    await userEvent.click(like);

    expect(like).toHaveAttribute('aria-pressed', 'false');
    expect(
      within(notice('heartbeat')).queryByText('heartbeat.feedback.liked')
    ).not.toBeInTheDocument();
  });

  it('on one notice leaves the others open', async () => {
    renderSignal();

    await userEvent.click(
      within(notice('interest')).getByRole('button', { name: 'interests.feedback.block' })
    );

    expect(within(notice('interest')).getByText('interests.feedback.blocked')).toBeInTheDocument();
    for (const button of within(notice('heartbeat')).getAllByRole('button'))
      expect(button).not.toHaveAttribute('aria-disabled');
  });

  it('asks nothing of the server', async () => {
    renderSignal();

    await userEvent.click(
      within(notice('interest')).getByRole('button', { name: 'interests.feedback.like' })
    );

    expect(world.fetch).not.toHaveBeenCalled();
  });
});

describe('the notifications of this device', () => {
  it.each([
    [{ isSupported: false, isConfigured: true }, 'notifications.unsupported'],
    [{ isSupported: true, isConfigured: false }, 'notifications.not_configured'],
  ])(
    'a device that cannot receive them reads the application’s own sentence, with no button',
    (fcm, sentence) => {
      world.fcm = { permissionStatus: 'default', ...fcm };

      renderSignal();

      expect(screen.getByText(sentence)).toBeInTheDocument();
      expect(enable()).not.toBeInTheDocument();
    }
  );

  it('opens the application’s prompt, which says whatever is true of this device', async () => {
    world.fcm = { isSupported: true, isConfigured: true, permissionStatus: 'denied' };
    renderSignal();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await userEvent.click(enable() as HTMLElement);

    expect(screen.getByRole('dialog', { name: 'the application’s prompt' })).toBeInTheDocument();
  });

  it('says « activées » only once the prompt has enrolled the device', async () => {
    // Granted is not enrolled: the browser may have said yes long ago, to a token since removed.
    world.fcm = { isSupported: true, isConfigured: true, permissionStatus: 'granted' };
    renderSignal();
    expect(screen.queryByText('onboarding.signal.allowed')).not.toBeInTheDocument();
    expect(enable()).toBeInTheDocument();

    await userEvent.click(enable() as HTMLElement);
    act(() => world.prompt?.onSuccess?.('token'));

    expect(screen.getByText('onboarding.signal.allowed')).toBeInTheDocument();
    expect(enable()).not.toBeInTheDocument();
    expect(host()).toHaveTextContent('onboarding.signal.lines.allowed');
  });
});

describe('the keyboard, through the prompt opened over the tour', () => {
  /** The step inside a dialogue, as the tour draws it: the prompt then opens over another. */
  const renderInDialogue = () => {
    world.realPrompt = true;
    const Wrapper = inTour();
    return render(
      <Wrapper>
        <Dialog open>
          <DialogContent>
            <DialogTitle>the tour</DialogTitle>
            <DialogDescription>its dialogue</DialogDescription>
            <SignalStep />
          </DialogContent>
        </Dialog>
      </Wrapper>
    );
  };

  it('comes back to the button when the prompt is closed without enrolling', async () => {
    renderInDialogue();

    await userEvent.click(enable() as HTMLElement);
    await userEvent.click(await screen.findByRole('button', { name: 'not now' }));

    await waitFor(() => expect(screen.queryByText('what is true of this device')).toBeNull());
    await waitFor(() => expect(enable()).toHaveFocus());
  });

  it('goes to « activées » when the prompt enrolled the device: the button it left is gone', async () => {
    renderInDialogue();

    await userEvent.click(enable() as HTMLElement);
    await userEvent.click(await screen.findByRole('button', { name: 'enrol' }));

    await waitFor(() => expect(screen.getByText('onboarding.signal.allowed')).toHaveFocus());
    expect(enable()).not.toBeInTheDocument();
  });
});

describe('the day, played', () => {
  beforeEach(() => {
    world.reduced = false;
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it('brings the notices one after the other', () => {
    renderSignal();

    expect(screen.queryByText(noticeEventLabelKey('heartbeat'))).not.toBeInTheDocument();

    act(() => void vi.advanceTimersByTime(1_000));
    expect(notice('heartbeat')).toBeInTheDocument();
    expect(screen.queryByText(noticeEventLabelKey('reminder'))).not.toBeInTheDocument();

    act(() => void vi.advanceTimersByTime(5_000));
    expect(notice('interest')).toBeInTheDocument();
    expect(notice('reminder')).toBeInTheDocument();
  });
});
