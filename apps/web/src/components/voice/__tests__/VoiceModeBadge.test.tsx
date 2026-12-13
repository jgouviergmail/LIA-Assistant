/**
 * VoiceModeBadge — the chat header's microphone, always there, an icon alone.
 * A tap speaks (a recording that ends at the first silence), a tap while it
 * records cancels it with nothing sent; a long press — pointer or held Space —
 * turns the wake word on or off where a phrase exists (or turns off one left
 * on), announced and persisted. No touch is ever cancelled: the click after a
 * finger's tap is the tap.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';

import { renderWithProviders, screen, fireEvent, act } from '@/__tests__/test-utils';
import type { useVoiceMode as useVoiceModeFn } from '@/hooks/useVoiceMode';

const { useVoiceMode } = vi.hoisted(() => ({ useVoiceMode: vi.fn() }));
vi.mock('@/hooks/useVoiceMode', () => ({ useVoiceMode }));
const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
const { patch } = vi.hoisted(() => ({ patch: vi.fn() }));
vi.mock('@/lib/api-client', () => ({ default: { patch } }));
const { toast } = vi.hoisted(() => ({
  toast: { info: vi.fn(), error: vi.fn(), success: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/logger', () => ({ logger: { warn: vi.fn(), error: vi.fn(), info: vi.fn() } }));

import { VoiceModeBadge } from '../VoiceModeBadge';

type VMHook = ReturnType<typeof useVoiceModeFn>;

/** At rest in French: the wake word off, its phrase available for the language. */
function vm(over: Partial<VMHook> = {}) {
  return {
    isEnabled: false,
    state: 'idle' as VMHook['state'],
    isRecording: false,
    isProcessing: false,
    isSpeaking: false,
    isListening: false,
    wakeWordState: 'idle' as VMHook['wakeWordState'],
    wakePhrase: null,
    stopWord: null,
    enable: vi.fn(),
    disable: vi.fn(),
    startRecording: vi.fn().mockResolvedValue(undefined),
    stopRecording: vi.fn(),
    cancelRecording: vi.fn(),
    isSupported: true,
    ...over,
  };
}

/** The wake word on and listening for its phrase. */
const LISTENING: Partial<VMHook> = {
  isEnabled: true,
  state: 'listening',
  isListening: true,
  wakeWordState: 'listening',
  wakePhrase: 'Dis LIA',
};

/** A language with no phrase yet: the wake word is unavailable. */
const NO_PHRASE: Partial<VMHook> = { wakeWordState: 'unavailable' };

/** Recording, from a tap or the phrase. */
const RECORDING: Partial<VMHook> = { state: 'recording', isRecording: true };

/** A finger's tap as a phone reports it; each touch event says whether it was cancelled. */
function fingerTap(badge: HTMLElement): { touchStart: boolean; touchEnd: boolean } {
  const touchStart = fireEvent.touchStart(badge, { touches: [{ clientX: 0, clientY: 0 }] });
  fireEvent.pointerDown(badge, { button: 0, pointerType: 'touch' });
  fireEvent.pointerUp(badge, { button: 0, pointerType: 'touch' });
  const touchEnd = fireEvent.touchEnd(badge, { touches: [] });
  fireEvent.click(badge);
  return { touchStart, touchEnd };
}

/** Holds a press for `ms` (fake timers), then releases it and lets the click follow. */
function holdPointer(badge: HTMLElement, ms: number, pointerType = 'mouse'): void {
  vi.useFakeTimers();
  try {
    fireEvent.pointerDown(badge, { button: 0, pointerType });
    act(() => {
      vi.advanceTimersByTime(ms);
    });
    fireEvent.pointerUp(badge, { button: 0, pointerType });
    fireEvent.click(badge);
  } finally {
    vi.useRealTimers();
  }
}

beforeEach(() => {
  vi.clearAllMocks();
  patch.mockResolvedValue({});
  useAuth.mockReturnValue({ refreshUser: vi.fn() });
  useVoiceMode.mockReturnValue(vm());
});

describe('VoiceModeBadge — a tap speaks', () => {
  it('stays in the header at rest, grey, named by what a tap does', () => {
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button', { name: 'chat.voice_mode.click_to_speak' });
    expect(badge).toBeEnabled();
    expect(badge).toHaveAttribute('aria-pressed', 'false');
    expect(badge.textContent).toBe('');
    // What a tap does, then what a long press does.
    expect(badge).toHaveAttribute(
      'title',
      'chat.voice_mode.click_to_speak\nchat.voice_mode.hold_to_enable_wake_word'
    );
    expect(badge).toHaveAccessibleDescription('chat.voice_mode.hold_to_enable_wake_word');
  });

  it('a tap at rest starts a recording, and changes no preference', async () => {
    const startRecording = vi.fn().mockResolvedValue(undefined);
    const enable = vi.fn();
    useVoiceMode.mockReturnValue(vm({ startRecording, enable }));
    const { user } = renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: 'chat.voice_mode.click_to_speak' }));
    expect(startRecording).toHaveBeenCalledTimes(1);
    expect(enable).not.toHaveBeenCalled();
    expect(patch).not.toHaveBeenCalled();
  });

  it('a finger starts it: no touch is cancelled, so the click after the tap arrives', () => {
    const startRecording = vi.fn().mockResolvedValue(undefined);
    useVoiceMode.mockReturnValue(vm({ startRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    // `fireEvent` answers false when a handler called preventDefault(): a
    // cancelled touchend is what swallowed every tap on phones (2026-12-06).
    expect(fingerTap(screen.getByRole('button'))).toEqual({ touchStart: true, touchEnd: true });
    expect(startRecording).toHaveBeenCalledTimes(1);
  });

  it('a tap while the wake word listens speaks now, without the phrase', async () => {
    const startRecording = vi.fn().mockResolvedValue(undefined);
    const disable = vi.fn();
    useVoiceMode.mockReturnValue(vm({ ...LISTENING, startRecording, disable }));
    const { user } = renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button', { name: 'chat.voice_mode.click_to_speak' });
    expect(badge).toHaveAccessibleDescription(
      'chat.voice_mode.hint_listening chat.voice_mode.hold_to_disable_wake_word'
    );
    await user.click(badge);
    expect(startRecording).toHaveBeenCalledTimes(1);
    expect(disable).not.toHaveBeenCalled();
  });

  it('names the stop command beside the phrase when the model ships it', () => {
    useVoiceMode.mockReturnValue(vm({ ...LISTENING, stopWord: 'LIA, stop' }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    expect(screen.getByRole('button')).toHaveAccessibleDescription(
      'chat.voice_mode.hint_listening_stop chat.voice_mode.hold_to_disable_wake_word'
    );
  });

  it('a tap while recording cancels it: nothing sent, nothing turned off', async () => {
    const cancelRecording = vi.fn();
    const stopRecording = vi.fn();
    const disable = vi.fn();
    useVoiceMode.mockReturnValue(vm({ ...RECORDING, cancelRecording, stopRecording, disable }));
    const { user } = renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button', { name: 'chat.voice_mode.click_to_cancel' });
    expect(badge).toHaveAttribute('aria-pressed', 'true');
    expect(badge).toHaveAccessibleDescription('chat.voice_mode.hint_recording');
    await user.click(badge);
    expect(cancelRecording).toHaveBeenCalledTimes(1);
    expect(stopRecording).not.toHaveBeenCalled();
    expect(disable).not.toHaveBeenCalled();
  });

  it('a finger cancels it too', () => {
    const cancelRecording = vi.fn();
    useVoiceMode.mockReturnValue(vm({ ...RECORDING, cancelRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    expect(fingerTap(screen.getByRole('button'))).toEqual({ touchStart: true, touchEnd: true });
    expect(cancelRecording).toHaveBeenCalledTimes(1);
  });

  it('disables the badge while the words are transcribed', () => {
    useVoiceMode.mockReturnValue(vm({ state: 'processing', isProcessing: true }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'chat.voice_mode.processing' })).toBeDisabled();
  });

  it('tells speaking from listening by its icon, now that no label does', () => {
    useVoiceMode.mockReturnValue(vm({ ...LISTENING, state: 'speaking', isSpeaking: true }));
    const { container, unmount } = renderWithProviders(
      <VoiceModeBadge onTranscription={vi.fn()} />
    );
    const speakingIcon = container.querySelector('svg')?.getAttribute('class');
    unmount();
    useVoiceMode.mockReturnValue(vm(LISTENING));
    const listening = renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const listeningIcon = listening.container.querySelector('svg')?.getAttribute('class');
    expect(speakingIcon).toBeTruthy();
    expect(speakingIcon).not.toBe(listeningIcon);
  });

  it('shows the initializing state while the wake-word model loads', () => {
    useVoiceMode.mockReturnValue(vm({ ...LISTENING, wakeWordState: 'loading', wakePhrase: null }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    expect(screen.getByRole('button')).toHaveAccessibleDescription(
      'chat.voice_mode.badge_initializing chat.voice_mode.hold_to_disable_wake_word'
    );
  });
});

describe('VoiceModeBadge — a long press turns the wake word on or off', () => {
  it('turns it on, announced and persisted, and the click that follows is no tap', () => {
    const enable = vi.fn();
    const startRecording = vi.fn().mockResolvedValue(undefined);
    useVoiceMode.mockReturnValue(vm({ enable, startRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    holdPointer(screen.getByRole('button'), 500);
    expect(enable).toHaveBeenCalledTimes(1);
    expect(startRecording).not.toHaveBeenCalled();
    // Announced beside the badge, never toasted: a toast stacks over the badge.
    expect(screen.getByRole('status')).toHaveTextContent('settings.voice_mode.enabled_success');
    expect(toast.success).not.toHaveBeenCalled();
    expect(patch).toHaveBeenCalledWith('/auth/me/voice-mode-preference', {
      voice_mode_enabled: true,
    });
  });

  it('turns it off where it listens, announced and persisted', () => {
    const disable = vi.fn();
    useVoiceMode.mockReturnValue(vm({ ...LISTENING, disable }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    holdPointer(screen.getByRole('button'), 500, 'touch');
    expect(disable).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('status')).toHaveTextContent('settings.voice_mode.disabled_success');
    expect(patch).toHaveBeenCalledWith('/auth/me/voice-mode-preference', {
      voice_mode_enabled: false,
    });
  });

  it('a held finger asks for no context menu', () => {
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    expect(fireEvent.contextMenu(screen.getByRole('button'))).toBe(false);
  });

  it('a press released before the threshold is a tap', () => {
    const enable = vi.fn();
    const startRecording = vi.fn().mockResolvedValue(undefined);
    useVoiceMode.mockReturnValue(vm({ enable, startRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button');
    vi.useFakeTimers();
    try {
      fireEvent.pointerDown(badge, { button: 0, pointerType: 'mouse' });
      act(() => {
        vi.advanceTimersByTime(200);
      });
      fireEvent.pointerUp(badge, { button: 0, pointerType: 'mouse' });
      fireEvent.click(badge);
      // Nothing left armed fires later.
      act(() => {
        vi.advanceTimersByTime(500);
      });
    } finally {
      vi.useRealTimers();
    }
    expect(enable).not.toHaveBeenCalled();
    expect(startRecording).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['the pointer leaves the badge', (badge: HTMLElement) => fireEvent.pointerLeave(badge)],
    [
      'the browser takes the pointer (a scroll)',
      (badge: HTMLElement) => fireEvent.pointerCancel(badge),
    ],
    ['the badge loses the focus', (badge: HTMLElement) => fireEvent.blur(badge)],
  ])('is cancelled when %s', (_why, interrupt) => {
    const enable = vi.fn();
    useVoiceMode.mockReturnValue(vm({ enable }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button');
    vi.useFakeTimers();
    try {
      fireEvent.pointerDown(badge, { button: 0, pointerType: 'touch' });
      interrupt(badge);
      act(() => {
        vi.advanceTimersByTime(500);
      });
    } finally {
      vi.useRealTimers();
    }
    expect(enable).not.toHaveBeenCalled();
  });

  it('a secondary button never arms it', () => {
    const enable = vi.fn();
    useVoiceMode.mockReturnValue(vm({ enable }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button');
    vi.useFakeTimers();
    try {
      fireEvent.pointerDown(badge, { button: 2, pointerType: 'mouse' });
      act(() => {
        vi.advanceTimersByTime(500);
      });
    } finally {
      vi.useRealTimers();
    }
    expect(enable).not.toHaveBeenCalled();
  });

  it('holding Space is the keyboard long press, and its release is no tap', () => {
    const enable = vi.fn();
    const startRecording = vi.fn().mockResolvedValue(undefined);
    useVoiceMode.mockReturnValue(vm({ enable, startRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button');
    vi.useFakeTimers();
    try {
      fireEvent.keyDown(badge, { key: ' ' });
      act(() => {
        vi.advanceTimersByTime(500);
      });
      fireEvent.keyUp(badge, { key: ' ' });
      // The browser activates a button on Space's release.
      fireEvent.click(badge);
    } finally {
      vi.useRealTimers();
    }
    expect(enable).toHaveBeenCalledTimes(1);
    expect(startRecording).not.toHaveBeenCalled();
  });

  it('a short Space press stays a tap', () => {
    const enable = vi.fn();
    const startRecording = vi.fn().mockResolvedValue(undefined);
    useVoiceMode.mockReturnValue(vm({ enable, startRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button');
    vi.useFakeTimers();
    try {
      fireEvent.keyDown(badge, { key: ' ' });
      act(() => {
        vi.advanceTimersByTime(200);
      });
      fireEvent.keyUp(badge, { key: ' ' });
      fireEvent.click(badge);
    } finally {
      vi.useRealTimers();
    }
    expect(enable).not.toHaveBeenCalled();
    expect(startRecording).toHaveBeenCalledTimes(1);
  });

  it('is never armed while a recording runs: holding it only cancels at release', () => {
    const disable = vi.fn();
    const cancelRecording = vi.fn();
    useVoiceMode.mockReturnValue(vm({ ...LISTENING, ...RECORDING, disable, cancelRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    holdPointer(screen.getByRole('button'), 800);
    expect(disable).not.toHaveBeenCalled();
    expect(cancelRecording).toHaveBeenCalledTimes(1);
  });

  it('where no phrase exists it is not offered: holding it is a tap', () => {
    const enable = vi.fn();
    const startRecording = vi.fn().mockResolvedValue(undefined);
    useVoiceMode.mockReturnValue(vm({ ...NO_PHRASE, enable, startRecording }));
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    const badge = screen.getByRole('button', { name: 'chat.voice_mode.click_to_speak' });
    expect(badge).toHaveAttribute('title', 'chat.voice_mode.click_to_speak');
    expect(badge).not.toHaveAttribute('aria-describedby');
    expect(fireEvent.contextMenu(badge)).toBe(true);
    holdPointer(badge, 800);
    expect(enable).not.toHaveBeenCalled();
    expect(startRecording).toHaveBeenCalledTimes(1);
  });

  it('where no phrase exists, it still turns off a preference left on', () => {
    const disable = vi.fn();
    useVoiceMode.mockReturnValue(
      vm({ ...NO_PHRASE, isEnabled: true, state: 'listening', isListening: true, disable })
    );
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    // Nothing listens: the badge stays grey, and says what a long press does.
    const badge = screen.getByRole('button', { name: 'chat.voice_mode.click_to_speak' });
    expect(badge).toHaveAccessibleDescription('chat.voice_mode.hold_to_disable_wake_word');
    holdPointer(badge, 500);
    expect(disable).toHaveBeenCalledTimes(1);
  });
});

describe('VoiceModeBadge — what cannot be pressed', () => {
  it.each([true, false])(
    'is disabled and says why when the browser cannot capture (wake word on: %s)',
    isEnabled => {
      useVoiceMode.mockReturnValue(vm({ isSupported: false, isEnabled }));
      renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
      expect(
        screen.getByRole('button', { name: 'chat.voice_mode.error_not_supported' })
      ).toBeDisabled();
    }
  );

  it.each([true, false])(
    'is disabled when the caller disables it (wake word on: %s)',
    isEnabled => {
      useVoiceMode.mockReturnValue(vm(isEnabled ? LISTENING : {}));
      renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} disabled />);
      expect(screen.getByRole('button')).toBeDisabled();
    }
  );
});

/**
 * The error the USER is shown is chosen from the failure, not from a generic
 * catch-all: a denied microphone, an unsupported browser and a broken ticket
 * exchange each deserve their own remedy. The component owns that mapping and
 * hands it to `useVoiceMode` as `onError`.
 */
describe('VoiceModeBadge — error surfacing', () => {
  /** Invoke the `onError` the component registered on the hook. */
  function raise(error: Error): void {
    const options = useVoiceMode.mock.calls[0]?.[0] as { onError?: (e: Error) => void } | undefined;
    options?.onError?.(error);
  }

  it.each([
    ['permission denied by the browser', 'chat.voice_mode.error_permission'],
    ['Permission denied', 'chat.voice_mode.error_permission'],
    ['getUserMedia is not supported here', 'chat.voice_mode.error_not_supported'],
    ['ticket exchange failed', 'chat.voice_mode.error_connection'],
    ['Connection closed', 'chat.voice_mode.error_connection'],
    ['boom', 'chat.voice_mode.error_generic'],
  ])('%s → %s', (message, expected) => {
    renderWithProviders(<VoiceModeBadge onTranscription={vi.fn()} />);
    raise(new Error(message));
    expect(toast.error).toHaveBeenCalledWith(expected);
  });
});
