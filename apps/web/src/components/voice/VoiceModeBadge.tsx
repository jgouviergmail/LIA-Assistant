'use client';

/**
 * VoiceModeBadge - the chat header's microphone (owner, 2026-12-06).
 *
 * ALWAYS rendered, as an icon alone at every width — the state rides the icon
 * and the colour, the words ride the accessible name, its descriptions and the
 * tooltip. Two gestures, in every language:
 * - A TAP speaks: it starts a recording, which ends by itself at the first
 *   silence and goes to LIA; a tap while it records cancels it, nothing sent
 *   (a press by mistake). The transcription in flight is disabled.
 * - A LONG PRESS (500 ms, or holding Space) turns the wake word on or off, the
 *   same preference as Settings › Voice. It is offered where a phrase exists
 *   for the interface language (French, « Dis LIA », in beta), or to turn off
 *   a preference left on where none does; never while a recording runs.
 *
 * Grey at rest, green while something listens or records:
 * - Idle (grey microphone): nothing listens, a tap speaks
 * - Unsupported browser (greyed, crossed microphone): disabled, named as such
 * - Initializing (amber spin): the wake-word model still loading
 * - Listening (green microphone): the wake word listens, a tap still speaks now
 * - Recording (green pulse): a tap cancels
 * - Processing (green spin): STT in progress, disabled
 * - Speaking (green audio lines): LIA's answer playing
 *
 * A finger reaches the badge as a pointer does: the long press listens to
 * pointer events and never cancels a touch. It used to call `preventDefault()`
 * on `touchend`, which cancels the click that follows a tap — on a phone the
 * badge answered no tap at all (measured in a touch Chromium, 2026-12-06).
 *
 * The wake word's two transitions persist the preference server-side, the same
 * PATCH the Settings › Voice switch sends, and are announced with that page's
 * own words through a polite status beside the badge — never a toast, which
 * the toaster would stack right over the badge.
 *
 * Usage:
 * ```tsx
 * <VoiceModeBadge
 *   onTranscription={(text) => sendMessage(text)}
 * />
 * ```
 */

import { useCallback, useId, useRef, useState } from 'react';
import { AudioLines, Mic, MicOff, Loader2 } from '@/lib/icons';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { HEADER_BADGE_TONE, HEADER_CONTROL_SHAPE } from '@/components/chat/header-chrome';
import { useVoiceMode } from '@/hooks/useVoiceMode';
import { useAuth } from '@/hooks/useAuth';
import apiClient from '@/lib/api-client';
import { logger } from '@/lib/logger';
import type { WakeListenerState } from '@/lib/audio/wake-word/listener';
import type { VoiceModeState } from '@/stores/voiceModeStore';

// Long-press duration in milliseconds
const LONG_PRESS_DURATION_MS = 500;

/** What the badge shows: at rest (idle, or the wake word loading or listening), or at work. */
type BadgePhase =
  | 'unsupported'
  | 'idle'
  | 'initializing'
  | 'listening'
  | 'recording'
  | 'processing'
  | 'speaking';

/** What the badge reads from the voice-mode hook to say where it stands. */
interface BadgeSignals {
  isSupported: boolean;
  isEnabled: boolean;
  wakeWordState: WakeListenerState;
  state: VoiceModeState;
}

/**
 * The badge's phase. At work, the recording's own state; at rest, the wake
 * word's: green only while it listens (or loads), grey when nothing listens —
 * the wake word off, or none for the interface language.
 */
function badgePhaseOf({ isSupported, isEnabled, wakeWordState, state }: BadgeSignals): BadgePhase {
  if (!isSupported) return 'unsupported';
  if (state === 'recording' || state === 'processing' || state === 'speaking') return state;
  if (!isEnabled || wakeWordState === 'unavailable') return 'idle';
  return wakeWordState === 'loading' ? 'initializing' : 'listening';
}

/**
 * Whether a long press turns the wake word on or off: where a phrase exists
 * for the interface language, or to turn off a preference left on where none
 * does — never while a recording or its transcription runs.
 */
function isLongPressOffered(
  phase: BadgePhase,
  isEnabled: boolean,
  wakeWordState: WakeListenerState
): boolean {
  if (phase === 'unsupported' || phase === 'recording' || phase === 'processing') return false;
  return isEnabled || wakeWordState !== 'unavailable';
}

const ICON_CLASSES = 'h-3.5 w-3.5';

/** One icon per phase: with no visible label, the icon carries the state. */
const PHASE_ICONS: Record<BadgePhase, React.ReactNode> = {
  unsupported: <MicOff className={ICON_CLASSES} />,
  idle: <Mic className={ICON_CLASSES} />,
  initializing: <Loader2 className={cn(ICON_CLASSES, 'animate-spin')} />,
  listening: <Mic className={ICON_CLASSES} />,
  recording: <Mic className={ICON_CLASSES} />,
  processing: <Loader2 className={cn(ICON_CLASSES, 'animate-spin')} />,
  speaking: <AudioLines className={ICON_CLASSES} />,
};

/**
 * At rest the badge takes the header's neutral tone (`header-chrome.ts`, shared
 * with the spaces indicator) — greyed, not hidden; listening or at work, the
 * green family it always had.
 */
const DISCREET_CLASSES = `${HEADER_BADGE_TONE} hover:bg-muted hover:text-foreground`;

const PHASE_CLASSES: Record<BadgePhase, string> = {
  unsupported: DISCREET_CLASSES,
  idle: DISCREET_CLASSES,
  initializing: 'bg-warning text-warning-foreground cursor-wait',
  listening: 'bg-success text-success-foreground hover:bg-success/90',
  recording: 'bg-success text-success-foreground hover:bg-success/90 animate-pulse',
  processing: 'bg-success/80 text-success-foreground cursor-wait',
  speaking: 'bg-success text-success-foreground hover:bg-success/90',
};

/** The badge's accessible name: what a tap does now, or why it cannot. */
function labelOf(t: TFunction, phase: BadgePhase): string {
  switch (phase) {
    case 'unsupported':
      return t('chat.voice_mode.error_not_supported');
    case 'recording':
      return t('chat.voice_mode.click_to_cancel');
    case 'processing':
      return t('chat.voice_mode.processing');
    default:
      return t('chat.voice_mode.click_to_speak');
  }
}

/**
 * What the microphone is doing, beside the name: the phrase to say (and the
 * word that cuts LIA's voice, when the model ships it) while the wake word
 * listens, the model loading, the recording, LIA's answer. Null when the name
 * says enough.
 */
function phaseDescriptionOf(
  t: TFunction,
  phase: BadgePhase,
  wake: { state: WakeListenerState; phrase: string | null; stopWord: string | null }
): string | null {
  switch (phase) {
    case 'initializing':
      return t('chat.voice_mode.badge_initializing');
    case 'listening':
      if (wake.state !== 'listening' || !wake.phrase) return null;
      return wake.stopWord
        ? t('chat.voice_mode.hint_listening_stop', { phrase: wake.phrase, stop: wake.stopWord })
        : t('chat.voice_mode.hint_listening', { phrase: wake.phrase });
    case 'recording':
      return t('chat.voice_mode.hint_recording');
    case 'speaking':
      return t('chat.voice_mode.speaking');
    default:
      return null;
  }
}

// ============================================================================
// Types
// ============================================================================

export interface VoiceModeBadgeProps {
  /** Callback when transcription is received. The optional ``meta`` payload
   *  carries STT cost metadata (set when the backend ran a remote provider). */
  onTranscription: (
    text: string,
    meta?: import('@/lib/voice-input-service').VoiceTranscriptionMeta
  ) => void;
  /** Callback when TTS should start */
  onStartSpeaking?: () => void;
  /** Callback when TTS finishes */
  onStopSpeaking?: () => void;
  /** The person spoke over LIA (her phrase, or the stop word): cut her voice */
  onInterrupt?: () => void;
  /** Disable the badge */
  disabled?: boolean;
  /** Additional CSS classes */
  className?: string;
}

// ============================================================================
// Component
// ============================================================================

export function VoiceModeBadge({
  onTranscription,
  onStartSpeaking,
  onStopSpeaking,
  onInterrupt,
  disabled = false,
  className,
}: VoiceModeBadgeProps) {
  const { t } = useTranslation();
  const { refreshUser } = useAuth();
  const phaseDescriptionId = useId();
  const longPressDescriptionId = useId();

  /**
   * Get user-friendly error message.
   */
  const getErrorMessage = useCallback(
    (err: Error): string => {
      if (err.message.includes('permission denied') || err.message.includes('Permission denied')) {
        return t('chat.voice_mode.error_permission');
      }
      if (err.message.includes('not supported')) {
        return t('chat.voice_mode.error_not_supported');
      }
      if (err.message.includes('ticket') || err.message.includes('Connection')) {
        return t('chat.voice_mode.error_connection');
      }
      return t('chat.voice_mode.error_generic');
    },
    [t]
  );

  const {
    isEnabled,
    state,
    isProcessing,
    wakeWordState,
    wakePhrase,
    stopWord,
    enable,
    disable,
    startRecording,
    cancelRecording,
    isSupported,
  } = useVoiceMode({
    onTranscription,
    onStartSpeaking,
    onStopSpeaking,
    onInterrupt,
    onError: err => {
      toast.error(getErrorMessage(err));
    },
  });

  const phase = badgePhaseOf({ isSupported, isEnabled, wakeWordState, state });
  const longPressOffered = isLongPressOffered(phase, isEnabled, wakeWordState);
  const label = labelOf(t, phase);
  const phaseDescription = phaseDescriptionOf(t, phase, {
    state: wakeWordState,
    phrase: wakePhrase,
    stopWord,
  });
  const longPressDescription = longPressOffered
    ? t(
        isEnabled
          ? 'chat.voice_mode.hold_to_disable_wake_word'
          : 'chat.voice_mode.hold_to_enable_wake_word'
      )
    : null;
  // What the microphone does, what a tap does, then what a long press does —
  // each on its own line, so no language has to join two sentences with
  // punctuation of ours.
  const tooltip = [phaseDescription, label, longPressDescription]
    .filter(line => line !== null)
    .join('\n');
  const describedBy = [
    phaseDescription ? phaseDescriptionId : null,
    longPressDescription ? longPressDescriptionId : null,
  ]
    .filter(id => id !== null)
    .join(' ');

  // Long-press state (the wake word on or off)
  const longPressTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [isLongPressing, setIsLongPressing] = useState(false);
  const didLongPressRef = useRef(false);

  /**
   * Sync voice mode preference to server.
   */
  const syncToServer = useCallback(
    async (enabled: boolean) => {
      try {
        await apiClient.patch('/auth/me/voice-mode-preference', {
          voice_mode_enabled: enabled,
        });
        await refreshUser();
      } catch (err) {
        logger.warn('voice_mode_badge_sync_failed', {
          component: 'VoiceModeBadge',
          error: err,
        });
        // Non-blocking - local state still works
      }
    },
    [refreshUser]
  );

  // Both transitions say what happened with the Settings › Voice page's own
  // words, and persist through the same PATCH that page sends. They are
  // ANNOUNCED (a polite status beside the badge), never toasted: the toaster
  // stacks at the top centre, right over this badge, so a toast saying « off »
  // swallowed the very click that turns the mode back on (measured in a real
  // Chromium, 2026-10-01). The badge's colour and icon show the state.
  const [announcement, setAnnouncement] = useState('');

  /** The long press: the wake word on where it is off, off where it is on. */
  const toggleWakeWord = useCallback(() => {
    if (isEnabled) {
      disable();
      setAnnouncement(t('settings.voice_mode.disabled_success'));
      void syncToServer(false);
    } else {
      enable();
      setAnnouncement(t('settings.voice_mode.enabled_success'));
      void syncToServer(true);
    }
  }, [isEnabled, enable, disable, t, syncToServer]);

  /** Cancels a long press not yet fired (release, leave, cancel, blur). */
  const cancelLongPress = useCallback(() => {
    setIsLongPressing(false);
    if (longPressTimerRef.current) {
      clearTimeout(longPressTimerRef.current);
      longPressTimerRef.current = null;
    }
  }, []);

  /**
   * Arms the long press where it is offered. Nothing else is armed: the click
   * that ends a short press is the tap.
   */
  const armLongPress = useCallback(() => {
    didLongPressRef.current = false;
    if (!longPressOffered) return;
    cancelLongPress();
    setIsLongPressing(true);
    longPressTimerRef.current = setTimeout(() => {
      longPressTimerRef.current = null;
      didLongPressRef.current = true;
      setIsLongPressing(false);
      toggleWakeWord();
    }, LONG_PRESS_DURATION_MS);
  }, [longPressOffered, cancelLongPress, toggleWakeWord]);

  /** A press starts with the primary button or a finger; nothing is cancelled. */
  const handlePointerDown = useCallback(
    (e: React.PointerEvent) => {
      if (e.button === 0) armLongPress();
    },
    [armLongPress]
  );

  /** A finger held on the badge is a long press, not a request for the context menu. */
  const handleContextMenu = useCallback(
    (e: React.MouseEvent) => {
      if (longPressOffered) e.preventDefault();
    },
    [longPressOffered]
  );

  /**
   * The keyboard's long press is holding Space: a button activates on Space's
   * RELEASE, so the click that follows a fired press is swallowed like a
   * pointer's. Enter activates on press, so it stays a tap.
   */
  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === ' ' && !e.repeat) armLongPress();
    },
    [armLongPress]
  );

  const handleKeyUp = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === ' ') cancelLongPress();
    },
    [cancelLongPress]
  );

  /** The tap: speak now, or cancel the recording under way (nothing sent). */
  const handleClick = useCallback(async () => {
    if (didLongPressRef.current) {
      didLongPressRef.current = false;
      return;
    }
    if (phase === 'recording') {
      cancelRecording();
      return;
    }
    await startRecording();
  }, [phase, cancelRecording, startRecording]);

  const isDisabled = disabled || !isSupported || isProcessing;

  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={handleClick}
        onPointerDown={handlePointerDown}
        onPointerUp={cancelLongPress}
        onPointerLeave={cancelLongPress}
        onPointerCancel={cancelLongPress}
        onContextMenu={handleContextMenu}
        onKeyDown={handleKeyDown}
        onKeyUp={handleKeyUp}
        onBlur={cancelLongPress}
        disabled={isDisabled}
        aria-label={label}
        aria-describedby={describedBy || undefined}
        aria-pressed={phase === 'recording'}
        title={tooltip}
        className={cn(
          // The header's one shape (`header-chrome.ts`): the discussion
          // selector's height. A phone gets a wider target (owner, 2026-12-06:
          // the selector beside it gives the room, its title truncating).
          HEADER_CONTROL_SHAPE,
          'min-w-12 px-2 sm:min-w-10 sm:px-3 touch-manipulation select-none transition-all duration-200',
          PHASE_CLASSES[phase],
          isLongPressing && 'scale-95 opacity-80',
          className
        )}
      >
        {PHASE_ICONS[phase]}
      </Button>
      {phaseDescription && (
        <span id={phaseDescriptionId} className="sr-only">
          {phaseDescription}
        </span>
      )}
      {longPressDescription && (
        <span id={longPressDescriptionId} className="sr-only">
          {longPressDescription}
        </span>
      )}
      <span role="status" className="sr-only">
        {announcement}
      </span>
    </>
  );
}
