'use client';

/**
 * useLiveSession — the React shell around `LiveSessionController` (ADR-299).
 *
 * One controller per mount, built with the real transport, player, microphone
 * and API client; the page hands the chat's doors through `bindings` and the
 * hook offers the latest bindings for the NEXT start without rebuilding it.
 * An open session keeps the discussion and chat doors captured at its start.
 * Two effects belong here and nowhere
 * else: the page visibility (a hidden page past the grace puts the session to
 * sleep, ADR-329) and the unmount (a session never outlives its page).
 *
 * A sleeping session's wake word listens in the interface's language, read
 * at each sleep — the controller is built once, the language may change.
 */
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { playReadyChime } from '@/lib/audio/ready-chime';
import { WakeListener } from '@/lib/audio/wake-word/listener';
import { wakeLanguageOf } from '@/lib/audio/wake-word/manifest';
import { isWakeWordSupported } from '@/lib/audio/wake-word/support';
import apiClient from '@/lib/api-client';
import { onLiveSessionEnded } from '@/lib/live/ended-elsewhere';
import { startMicCapture } from '@/lib/live/mic-capture';
import { PcmStreamPlayer } from '@/lib/live/pcm-player';
import { RoutedLivePlayer } from '@/lib/voice-output/live-player';
import { avatarEngine, awaitAvatarReady } from '@/lib/avatars/runtime';
import {
  LiveSessionController,
  type LiveChatBindings,
  type LiveSpokenMeta,
} from '@/lib/live/session-controller';
import { isSessionOpen } from '@/lib/live/session-machine';
import { isAppleMobile, isLiveSupported } from '@/lib/live/support';
import { createLiveTransport } from '@/lib/live/transports';
import type { LiveOutcome, LiveSessionMode } from '@/lib/live/types';
import type { TrainingLiveDestination } from '@/lib/live/training-destination';
import { useLiveStore } from '@/stores/liveStore';

export type { LiveChatBindings, LiveSpokenMeta };

export interface UseLiveSessionReturn {
  /** Open a session, delegated unless said (ADR-300 wave 4: `direct`). */
  start: (mode?: LiveSessionMode) => Promise<void>;
  startTraining: (destination: TrainingLiveDestination) => Promise<void>;
  end: (outcome?: LiveOutcome) => Promise<void>;
  toggleMute: () => void;
  /** The person's camera on or off, where the session offers it (ADR-299 amendment 2026-12-04). */
  toggleCamera: () => Promise<void>;
  /** The device's other camera. */
  switchCamera: () => Promise<void>;
  /** Prolong the session on the person's explicit word; false when the API refused. */
  extend: () => Promise<boolean>;
  /** The person let the extension dialog go. */
  declineExtension: () => void;
  /** Put the session to sleep: nothing billed until it wakes (ADR-329). */
  standby: () => Promise<void>;
  /** Wake a sleeping session (its phrase wakes it by itself). */
  wake: () => Promise<void>;
}

export function useLiveSession(
  readChat: () => LiveChatBindings | null,
  ownerId?: string
): UseLiveSessionReturn & { stopAll: () => Promise<void> } {
  const { i18n } = useTranslation();
  // One controller per mount (a lazy initial state, never re-created); the
  // next start receives the selected discussion's bindings by an effect.
  const [controller] = useState(
    () =>
      new LiveSessionController({
        api: apiClient,
        createTransport: createLiveTransport,
        // Give iOS PCM playback headroom for uneven WebSocket arrivals; WebRTC
        // transports own their audio and never use this player.
        createPlayer: purpose => {
          const player = new PcmStreamPlayer(isAppleMobile() ? 120 : 0);
          return purpose === 'training' ? player : new RoutedLivePlayer(player, avatarEngine);
        },
        startMic: startMicCapture,
        isSupported: isLiveSupported,
        chat: null,
        createWakeListener: options => (isWakeWordSupported() ? new WakeListener(options) : null),
        // The i18n instance is the app's singleton: its language is the current one.
        wakeLanguage: () => wakeLanguageOf(i18n.language),
        chime: playReadyChime,
        awaitAvatar: awaitAvatarReady,
      })
  );
  // A session ended elsewhere cuts this page's provider connection at once (2026-12-16).
  useEffect(() => onLiveSessionEnded(id => controller.endedElsewhere(id)), [controller]);

  useEffect(() => {
    const onVisibility = () => controller.pageHidden(document.visibilityState === 'hidden');
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [controller]);

  // A closed tab ends its session on the server (2026-12-17).
  useEffect(() => {
    const onPageHide = () => controller.leavePage();
    window.addEventListener('pagehide', onPageHide);
    return () => window.removeEventListener('pagehide', onPageHide);
  }, [controller]);

  useEffect(
    () => () => {
      const { status } = useLiveStore.getState();
      if (status === 'minting' || isSessionOpen(status)) void controller.end('ended');
    },
    [controller]
  );

  // A start asked from the header (this page or another one): consumed once,
  // here, by the only session that holds the chat's doors — in the mode asked.
  useEffect(() => {
    const consume = () => {
      const chat = readChat();
      if (!chat) return;
      const mode = useLiveStore.getState().consumeStart(ownerId);
      if (mode === null) return;
      controller.setChat(chat);
      void controller.start(mode);
    };
    consume();
    return useLiveStore.subscribe(state => {
      if (state.pendingStart !== null) consume();
    });
  }, [controller, ownerId, readChat]);

  const start = useCallback(
    async (mode?: LiveSessionMode) => {
      const chat = readChat();
      if (!chat) return;
      controller.setChat(chat);
      await controller.start(mode);
    },
    [controller, readChat]
  );
  const end = useCallback((outcome?: LiveOutcome) => controller.end(outcome), [controller]);
  const startTraining = useCallback(
    (destination: TrainingLiveDestination) => controller.startTraining(destination),
    [controller]
  );
  const stopAll = useCallback(() => controller.stopAll(), [controller]);
  const toggleMute = useCallback(() => controller.toggleMute(), [controller]);
  const toggleCamera = useCallback(() => controller.toggleCamera(), [controller]);
  const switchCamera = useCallback(() => controller.switchCamera(), [controller]);
  const extend = useCallback(() => controller.extend(), [controller]);
  const declineExtension = useCallback(() => controller.declineExtension(), [controller]);
  const standby = useCallback(() => controller.standby('manual'), [controller]);
  const wake = useCallback(() => controller.wake(), [controller]);

  return {
    start,
    startTraining,
    end,
    stopAll,
    toggleMute,
    toggleCamera,
    switchCamera,
    extend,
    declineExtension,
    standby,
    wake,
  };
}
