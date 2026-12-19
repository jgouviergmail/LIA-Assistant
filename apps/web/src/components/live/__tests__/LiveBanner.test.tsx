/**
 * LiveBanner — a status line above the thread (ADR-299, spec A11): a named
 * region, live captions, mute / stop / end reachable by
 * keyboard, nothing while idle, and an unexpected ending told once. Where the
 * session's model sees, the camera: offered beside the microphone, its preview
 * and witness while on, a refusal told once (ADR-299 amendment 2026-12-04).
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { act, renderWithProviders, screen, waitFor } from '@/__tests__/test-utils';
import { useLiveStore } from '@/stores/liveStore';

const toast = vi.hoisted(() => ({ error: vi.fn(), info: vi.fn(), success: vi.fn() }));
vi.mock('sonner', () => ({ toast }));
const endCurrent = vi.hoisted(() => vi.fn(async () => {}));
vi.mock('@/hooks/useEndCurrentLiveSession', () => ({ useEndCurrentLiveSession: () => endCurrent }));

import { LiveBanner } from '../LiveBanner';

const session = {
  start: vi.fn(async () => {}),
  startTraining: vi.fn(async () => {}),
  end: vi.fn(async () => {}),
  toggleMute: vi.fn(),
  toggleCamera: vi.fn(async () => {}),
  switchCamera: vi.fn(async () => {}),
  extend: vi.fn(async () => true),
  declineExtension: vi.fn(),
  standby: vi.fn(async () => {}),
  wake: vi.fn(async () => {}),
};

function live() {
  const store = useLiveStore.getState();
  store.begin('a'.repeat(32));
  store.apply('minted');
  store.apply('setup_complete');
}

/** A session asleep (ADR-329), its wake word in the given state. */
function asleep(wakeWord: 'listening' | 'loading' | 'unavailable' = 'listening') {
  live();
  const store = useLiveStore.getState();
  store.markLive(Date.now() - 65_000);
  store.enterStandby({ at: Date.now(), deadline: Date.now() + 3_600_000 });
  store.setWakeWord(wakeWord, wakeWord === 'listening' ? 'Dis LIA' : null);
}

/** The policy the API publishes for a session whose model sees. */
const VIDEO = {
  frame_interval_ms: 1000,
  max_edge_px: 768,
  jpeg_quality: 0.7,
  resolution: 'medium' as const,
};

describe('the camera of a live session', () => {
  beforeEach(() => {
    useLiveStore.getState().reset();
    vi.clearAllMocks();
    // jsdom has no MediaStream: a bare one stands in, its identity all the preview reads.
    vi.stubGlobal('MediaStream', class {});
  });

  it('is not offered where the session published no policy', () => {
    live();
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.queryByRole('button', { name: 'live.camera.toggle' })).toBeNull();
  });

  it('is offered beside the microphone, off until the person turns it on', async () => {
    live();
    useLiveStore.getState().setVideo(VIDEO);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);

    const control = screen.getByRole('button', { name: 'live.camera.toggle' });
    expect(control).toHaveAttribute('aria-pressed', 'false');
    expect(screen.queryByTestId('live-camera-preview')).toBeNull();
    await userEvent.click(control);
    expect(session.toggleCamera).toHaveBeenCalledTimes(1);
  });

  it('shows what LIA sees while on, with its witness and the other camera', async () => {
    live();
    useLiveStore.getState().setVideo(VIDEO);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    const stream = new MediaStream();

    act(() =>
      useLiveStore
        .getState()
        .setCamera({ status: 'on', facing: 'user', stream, canSwitch: true, refusal: null })
    );

    expect(screen.getByRole('button', { name: 'live.camera.toggle' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    const preview = screen.getByLabelText('live.camera.preview');
    expect(preview).toHaveProperty('srcObject', stream);
    expect(screen.getByText('live.camera.on_notice')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'live.camera.switch' }));
    expect(session.switchCamera).toHaveBeenCalledTimes(1);

    // Off, the preview leaves and lets go of the stream.
    act(() =>
      useLiveStore
        .getState()
        .setCamera({ status: 'off', facing: 'user', stream: null, canSwitch: true, refusal: null })
    );
    expect(screen.queryByTestId('live-camera-preview')).toBeNull();
    expect(preview).toHaveProperty('srcObject', null);
  });

  it('opens nothing more while the camera opens, the press refused', async () => {
    live();
    useLiveStore.getState().setVideo(VIDEO);
    useLiveStore.getState().setCamera({
      status: 'starting',
      facing: 'user',
      stream: null,
      canSwitch: false,
      refusal: null,
    });
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);

    const control = screen.getByRole('button', { name: 'live.camera.toggle' });
    expect(control).toHaveAttribute('aria-busy', 'true');
    await userEvent.click(control);
    expect(session.toggleCamera).not.toHaveBeenCalled();
  });

  it('is not offered asleep: a sleeping session holds no camera', () => {
    asleep();
    useLiveStore.getState().setVideo(VIDEO);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.queryByRole('button', { name: 'live.camera.toggle' })).toBeNull();
  });

  it.each(['denied', 'unavailable'] as const)('tells a refusal once, by its kind (%s)', refusal => {
    live();
    useLiveStore.getState().setVideo(VIDEO);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);

    act(() =>
      useLiveStore
        .getState()
        .setCamera({ status: 'off', facing: 'user', stream: null, canSwitch: false, refusal })
    );

    expect(toast.error).toHaveBeenCalledTimes(1);
    expect(toast.error).toHaveBeenCalledWith(`live.camera.${refusal}`);
  });
});

describe('LiveBanner', () => {
  beforeEach(() => {
    useLiveStore.getState().reset();
    vi.clearAllMocks();
  });

  it('renders nothing while idle', () => {
    const { container } = renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('offers no ordinary controls, captions or toast for a private rehearsal', () => {
    const store = useLiveStore.getState();
    store.begin('private', 'direct', undefined, 'training');
    store.apply('minted');
    store.apply('setup_complete');
    const { container } = renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    expect(toast.success).not.toHaveBeenCalled();
    act(() => store.finish('error', 'private_error'));
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('shows the state, the last caption, and reachable controls while live', async () => {
    live();
    useLiveStore.getState().pushCaption('user', 'hello', true);
    useLiveStore.getState().pushCaption('assistant', 'hi', true);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.getByRole('region', { name: 'live.captions.title' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('live.status.live');
    // Folded: only the last line.
    expect(screen.getByText('hi')).toBeInTheDocument();
    expect(screen.queryByText('hello')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'live.captions.show' }));
    expect(screen.getByText('hello')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'live.mic.mute' }));
    expect(session.toggleMute).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole('button', { name: 'live.button.end' }));
    expect(session.end).toHaveBeenCalledWith('ended');
  });

  it('never shows a line that says nothing, such as a cue alone (ADR-373)', async () => {
    live();
    const store = useLiveStore.getState();
    const heard = (text: string) => text.replace(/\[[^\]]*\]/g, '').trim();
    store.pushCaption('assistant', 'You have two meetings.', true, heard);
    store.pushCaption('assistant', '[sighs]', true, heard);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    // Folded, the last line that SAID something is the one shown.
    expect(screen.getByText('You have two meetings.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'live.captions.show' }));
    expect(screen.getAllByText('live.captions.lia')).toHaveLength(1);
  });

  it('folds the captions behind a named icon button, the meter under the last caption', () => {
    live();
    const store = useLiveStore.getState();
    store.pushCaption('assistant', 'hi', true);
    store.setRates(
      {
        pricing_unit: 'per_1m_tokens',
        input_unit_price: 0.75,
        output_unit_price: 4.5,
        audio_input_unit_price: 3,
        audio_output_unit_price: 12,
        usd_eur_rate: 0.9,
      },
      null
    );
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    const fold = screen.getByRole('button', { name: 'live.captions.show' });
    // An icon, like its neighbours: the name is the accessible one, not visible text.
    expect(fold).toHaveTextContent('');
    expect(fold).toHaveAttribute('aria-expanded', 'false');
    expect(fold.querySelector('svg')).not.toBeNull();
    // The meter follows the captions in the band, set off by its bar.
    const banner = screen.getByTestId('live-banner');
    const captions = banner.querySelector('ol');
    const meter = screen.getByTestId('live-meter');
    expect(captions).not.toBeNull();
    expect(
      captions!.compareDocumentPosition(meter) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(meter.className).toContain('border-l-2');
    // A clear gap above, so the figures do not read as part of the exchange.
    expect(meter.className).toContain('mt-2');
  });

  it('marks the muted state with aria-pressed and names the unmute action', () => {
    live();
    useLiveStore.getState().setMuted(true);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'live.mic.unmute' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
  });

  it('offers Stop only while a delegation runs, and it goes through onStopAll', async () => {
    live();
    const onStopAll = vi.fn();
    renderWithProviders(<LiveBanner session={session} onStopAll={onStopAll} />);
    expect(screen.queryByRole('button', { name: 'live.button.stop_all' })).not.toBeInTheDocument();
    act(() => useLiveStore.getState().setDelegating(true));
    expect(screen.getByRole('status')).toHaveTextContent('live.status.delegating');
    await userEvent.click(screen.getByRole('button', { name: 'live.button.stop_all' }));
    expect(onStopAll).toHaveBeenCalledTimes(1);
  });

  it('names a DIRECT session, says LIA is looking up during a lookup, and offers no Stop (ADR-300 wave 4)', () => {
    // A direct session runs no chat turn: nothing to stop, and the wait is a lookup.
    const store = useLiveStore.getState();
    store.begin('a'.repeat(32), 'direct');
    store.apply('minted');
    store.apply('setup_complete');
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.getByRole('status')).toHaveTextContent('live.status.direct');
    expect(screen.getByRole('status')).toHaveTextContent('live.status.live');
    act(() => useLiveStore.getState().setDelegating(true));
    expect(screen.getByRole('status')).toHaveTextContent('live.status.looking_up');
    expect(screen.getByRole('status')).not.toHaveTextContent('live.status.delegating');
    expect(screen.queryByRole('button', { name: 'live.button.stop_all' })).not.toBeInTheDocument();
    // The notice: LIA keeps nothing of a direct exchange (owner request 2026-09-19).
    expect(screen.getByRole('note')).toHaveTextContent('live.direct_notice');
  });

  it('carries no recording notice on a delegated session, whose exchanges ARE kept', () => {
    live();
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
  });

  it('offers no held-to-talk button: a live session is always automatic', () => {
    live();
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.queryByRole('button', { pressed: true })).toBeNull();
    expect(screen.getByRole('button', { name: 'live.mic.mute' })).toBeVisible();
  });

  it('announces the last seconds of a silence in the status line', () => {
    live();
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    act(() => useLiveStore.getState().setIdleCountdown(3));
    expect(screen.getByRole('status')).toHaveTextContent('live.status.idle_countdown');
    act(() => useLiveStore.getState().setIdleCountdown(null));
    expect(screen.getByRole('status')).not.toHaveTextContent('live.status.idle_countdown');
  });

  it('offers the extension in a dialog: Extend asks the session, Let it end declines', async () => {
    live();
    useLiveStore.getState().setExtensionMinutes(10);
    useLiveStore.getState().setExpiry(Date.now() + 45_000, 0);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    act(() => useLiveStore.getState().offerExtension(true));
    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveTextContent('live.extend.title');
    await userEvent.click(screen.getByRole('button', { name: 'live.extend.confirm' }));
    expect(session.extend).toHaveBeenCalledTimes(1);
    act(() => useLiveStore.getState().offerExtension(true));
    await userEvent.click(screen.getByRole('button', { name: 'live.extend.decline' }));
    expect(session.declineExtension).toHaveBeenCalled();
  });

  it('asks the extension once, the dialog leaving with the press', async () => {
    live();
    let settle: ((extended: boolean) => void) | undefined;
    // As the controller does: the offer is withdrawn before the request leaves.
    session.extend.mockImplementationOnce(() => {
      useLiveStore.getState().offerExtension(false);
      return new Promise<boolean>(resolve => {
        settle = resolve;
      });
    });
    useLiveStore.getState().setExpiry(Date.now() + 45_000, 0);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    act(() => useLiveStore.getState().offerExtension(true));

    await userEvent.click(screen.getByRole('button', { name: 'live.extend.confirm' }));

    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(session.extend).toHaveBeenCalledTimes(1);
    await act(async () => settle?.(true));
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('tells when an extension was refused', async () => {
    live();
    session.extend.mockResolvedValueOnce(false);
    useLiveStore.getState().setExpiry(Date.now() + 45_000, 0);
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    act(() => useLiveStore.getState().offerExtension(true));
    await userEvent.click(screen.getByRole('button', { name: 'live.extend.confirm' }));
    expect(toast.error).toHaveBeenCalledWith('live.extend.failed');
  });

  it('tells a failed start once, by its code, and then stays quiet', () => {
    useLiveStore.getState().finish('error', 'connector_missing');
    const { rerender } = renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.error).toHaveBeenCalledWith('live.error.connector_missing');
    expect(useLiveStore.getState().outcome).toBeNull();
    rerender(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.error).toHaveBeenCalledTimes(1);
  });

  it('offers to end the session the account holds elsewhere when a start is refused for it', () => {
    // One voice session at a time (owner rule 2026-12-16): nothing starts beside
    // it, and the person ends it on their own word — never automatically.
    useLiveStore.getState().finish('error', 'session_in_progress');
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.error).toHaveBeenCalledTimes(1);
    const call = toast.error.mock.calls[0];
    const message: unknown = call[0];
    const options = call[1] as { action: { label: string; onClick: () => void } };
    expect(message).toBe('live.error.session_in_progress');
    expect(options.action.label).toBe('live.end_current.action');
    expect(endCurrent).not.toHaveBeenCalled();
    options.action.onClick();
    expect(endCurrent).toHaveBeenCalledTimes(1);
  });

  it('tells a start held by an unsettled opening as such, with nothing to end', () => {
    useLiveStore.getState().finish('error', 'opening_unsettled');
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.error).toHaveBeenCalledWith('live.error.opening_unsettled');
  });

  it('tells a start refused for a phone call under way, with no action to take', () => {
    useLiveStore.getState().finish('error', 'phone_call_in_progress');
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.error).toHaveBeenCalledWith('live.error.phone_call_in_progress');
  });

  it('greets the session once it is live, once per session, like the spoken replies do', () => {
    // Owner decision 2026-09-19: the live entry answers like « Spoken replies »
    // — with a toast — on the session's OWN opening, never on the click.
    const store = useLiveStore.getState();
    store.begin('a'.repeat(32));
    store.apply('minted');
    const { rerender, unmount } = renderWithProviders(
      <LiveBanner session={session} onStopAll={vi.fn()} />
    );
    expect(toast.success).not.toHaveBeenCalled();
    act(() => store.apply('setup_complete'));
    expect(toast.success).toHaveBeenCalledWith('live.toast.started');
    // A reconnection is the same session: no second greeting.
    act(() => {
      store.apply('socket_closed');
      store.apply('setup_complete');
    });
    rerender(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.success).toHaveBeenCalledTimes(1);
    // Selecting a different discussion remounts the banner with the same session.
    unmount();
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.success).toHaveBeenCalledTimes(1);
    // A new session greets again.
    act(() => {
      store.finish('ended');
      store.acknowledge();
      store.begin('b'.repeat(32));
      store.apply('minted');
      store.apply('setup_complete');
    });
    expect(toast.success).toHaveBeenCalledTimes(2);
  });

  it('draws the meter in the chat vocabulary: tokens in and out, the cost, the context (ADR-300 wave 3)', () => {
    live();
    const store = useLiveStore.getState();
    store.setRates(
      {
        pricing_unit: 'per_1m_tokens',
        input_unit_price: 0.75,
        output_unit_price: 4.5,
        audio_input_unit_price: 3,
        audio_output_unit_price: 12,
        usd_eur_rate: 0.9,
      },
      null
    );
    store.reportUsage({
      tokens: {
        textIn: 1029,
        audioIn: 198,
        videoIn: 0,
        cachedTextIn: 0,
        cachedAudioIn: 0,
        cachedVideoIn: 0,
        textOut: 20,
        audioOut: 48,
        thoughts: 115,
        context: 1295,
      },
    });
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    const meter = screen.getByTestId('live-meter');
    expect(meter).toHaveTextContent('1 227 IN');
    expect(meter).toHaveTextContent('183 OUT');
    expect(meter).toHaveTextContent('live.meter.context');
    // (1029×0.75 + 198×3 + 135×4.5 + 48×12) / 1e6 × 0.9 ≈ 0,0023 €
    expect(meter).toHaveTextContent('0,0023');
    expect(meter).toHaveAttribute('title', 'live.meter.hint');
  });

  it('says the cost is unavailable, never a partial figure, when the audio rate is not declared', () => {
    live();
    const store = useLiveStore.getState();
    store.setRates(
      {
        pricing_unit: 'per_1m_tokens',
        input_unit_price: 0.75,
        output_unit_price: 4.5,
        audio_input_unit_price: null,
        audio_output_unit_price: null,
        usd_eur_rate: 0.9,
      },
      null
    );
    store.reportUsage({
      tokens: {
        textIn: 100,
        audioIn: 50,
        videoIn: 0,
        cachedTextIn: 0,
        cachedAudioIn: 0,
        cachedVideoIn: 0,
        textOut: 10,
        audioOut: 20,
        thoughts: 0,
        context: 180,
      },
    });
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.getByTestId('live-meter')).toHaveTextContent('live.meter.cost_unavailable');
    expect(screen.getByTestId('live-meter')).not.toHaveTextContent('€');
  });

  it('meters a minute-billed session by its clock, corrected upward by the provider', () => {
    vi.useFakeTimers();
    try {
      live();
      const store = useLiveStore.getState();
      store.setRates(
        {
          pricing_unit: 'per_audio_minute',
          input_unit_price: 0.05,
          output_unit_price: 0,
          audio_input_unit_price: null,
          audio_output_unit_price: null,
          usd_eur_rate: 0.9,
        },
        null
      );
      store.markLive(Date.now());
      renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
      act(() => {
        vi.advanceTimersByTime(60_000);
      });
      const meter = screen.getByTestId('live-meter');
      expect(meter).toHaveTextContent('⏱ 1:00');
      expect(meter).toHaveTextContent('0,0450');
      act(() => {
        store.reportUsage({ duration: { seconds: 90, contextRatio: 0.12 } });
      });
      expect(meter).toHaveTextContent('⏱ 1:30');
      expect(meter).toHaveTextContent('live.meter.context');
      expect(meter).not.toHaveTextContent('IN');
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows no meter before the start published the rates', () => {
    live();
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(screen.queryByTestId('live-meter')).toBeNull();
  });

  it("tells a provider close as information, with the provider's own word, and says nothing of an ending the person chose", () => {
    useLiveStore.getState().finish('provider_closed', null, 'close 1007: Unsupported voice');
    renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
    expect(toast.info).toHaveBeenCalledTimes(1);
    expect(toast.info).toHaveBeenCalledWith(
      'live.captions.title · live.outcome.provider_closed — close 1007: Unsupported voice'
    );
    act(() => useLiveStore.getState().finish('ended'));
    expect(toast.info).toHaveBeenCalledTimes(1);
    expect(toast.error).not.toHaveBeenCalled();
  });

  describe('standby (ADR-329)', () => {
    it('offers standby while live and while LIA speaks, closed while LIA works', async () => {
      live();
      const { unmount } = renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
      const door = screen.getByRole('button', { name: 'live.button.standby' });
      expect(door).toBeEnabled();
      await userEvent.click(door);
      expect(session.standby).toHaveBeenCalledTimes(1);
      // The person's own act cuts the voice (owner request 2026-10-01): only the
      // silence clock waits for the end of an answer.
      act(() => useLiveStore.getState().setVoiceState('speaking'));
      const speaking = screen.getByRole('button', { name: 'live.button.standby' });
      expect(speaking).toBeEnabled();
      await userEvent.click(speaking);
      expect(session.standby).toHaveBeenCalledTimes(2);
      act(() => {
        useLiveStore.getState().setVoiceState('idle');
        useLiveStore.getState().setDelegating(true);
      });
      // Closed, never disabled: a door holding the focus keeps it.
      const closed = screen.getByRole('button', { name: 'live.button.standby' });
      expect(closed).not.toBeDisabled();
      expect(closed).toHaveAttribute('aria-disabled', 'true');
      await userEvent.click(closed);
      expect(session.standby).toHaveBeenCalledTimes(2);
      unmount();
    });

    it('keeps the keyboard focus on its door through the sleep, the connection and the wake', async () => {
      live();
      renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
      const door = screen.getByRole('button', { name: 'live.button.standby' });
      door.focus();
      act(() =>
        useLiveStore.getState().enterStandby({ at: Date.now(), deadline: Date.now() + 60_000 })
      );
      expect(screen.getByRole('button', { name: 'live.button.wake' })).toHaveFocus();
      act(() => useLiveStore.getState().leaveStandby());
      // Opening the connection: the door stays, closed, and keeps the focus.
      const opening = screen.getByRole('button', { name: 'live.button.standby' });
      expect(opening).toBe(door);
      expect(opening).not.toBeDisabled();
      expect(opening).toHaveAttribute('aria-disabled', 'true');
      expect(opening).toHaveFocus();
      await userEvent.click(opening);
      expect(session.standby).not.toHaveBeenCalled();
      act(() => useLiveStore.getState().apply('setup_complete'));
      expect(opening).not.toHaveAttribute('aria-disabled');
      expect(opening).toHaveFocus();
    });

    it('says the session sleeps and what wakes it, offers Wake up and hides the microphone', async () => {
      asleep('listening');
      renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
      expect(screen.getByRole('status')).toHaveTextContent('live.status.standby');
      expect(screen.getByTestId('live-standby-note')).toHaveTextContent('live.standby.listening');
      expect(screen.queryByRole('button', { name: /live\.mic\./ })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'live.button.standby' })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole('button', { name: 'live.button.wake' }));
      expect(session.wake).toHaveBeenCalledTimes(1);
      // End stays reachable while asleep.
      await userEvent.click(screen.getByRole('button', { name: 'live.button.end' }));
      expect(session.end).toHaveBeenCalledWith('ended');
    });

    it.each(['loading', 'unavailable'] as const)(
      'points at the button when no phrase listens (%s)',
      state => {
        asleep(state);
        renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
        expect(screen.getByTestId('live-standby-note')).toHaveTextContent(
          'live.standby.button_only'
        );
      }
    );

    it('asks an iPhone to keep its screen on while asleep', () => {
      const agent = vi.spyOn(navigator, 'userAgent', 'get');
      agent.mockReturnValue('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)');
      asleep();
      try {
        const { unmount } = renderWithProviders(
          <LiveBanner session={session} onStopAll={vi.fn()} />
        );
        expect(screen.getByTestId('live-standby-note')).toHaveTextContent('live.standby.screen_on');
        unmount();
      } finally {
        agent.mockRestore();
      }
      // Any other browser: the same sleep, no such hint.
      renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
      expect(screen.getByTestId('live-standby-note')).not.toHaveTextContent(
        'live.standby.screen_on'
      );
    });

    it('tells a refused wake once, by its code or generically, the session still asleep', () => {
      asleep();
      renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
      act(() => useLiveStore.getState().refuseWake('mint_rate_limited'));
      expect(toast.error).toHaveBeenCalledWith('live.error.mint_rate_limited');
      expect(useLiveStore.getState().wakeRefusal).toBeNull();
      act(() => useLiveStore.getState().refuseWake(null));
      expect(toast.error).toHaveBeenLastCalledWith('live.wake.refused');
      expect(toast.error).toHaveBeenCalledTimes(2);
      expect(useLiveStore.getState().status).toBe('standby');
    });

    it('freezes the meter clock on the time spent awake', () => {
      asleep();
      useLiveStore.getState().setRates(
        {
          pricing_unit: 'per_audio_minute',
          input_unit_price: 0.05,
          output_unit_price: 0,
          audio_input_unit_price: null,
          audio_output_unit_price: null,
          usd_eur_rate: 0.9,
        },
        null
      );
      renderWithProviders(<LiveBanner session={session} onStopAll={vi.fn()} />);
      expect(screen.getByTestId('live-meter')).toHaveTextContent('⏱ 1:05');
    });
  });
});
