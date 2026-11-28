'use client';
import type { WorldSpeech } from './speech';

import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from 'react';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import type { SceneHost } from './scene-interactions';
import { WORLD } from './definition';
import { createRuntime, type WorldRuntime } from './runtime';
import type { Quality, WorldActingState, WorldSnapshot } from './types';
import type { WorldDriver } from './shared-simulation';
import type { HomeSkin } from './home-projection';
import { NEUTRAL_ATMOSPHERE, type Atmosphere } from './atmosphere';
import type { PrivateSignalPresentation } from './private-signal-projection';
import type { WorldActingSource } from './useWorldActingSource';
import type { Season } from './season';
import type { RemarkScene } from './lia-remarks';
import type { WorldRemarkSource } from './useWorldRemarks';
import type { CosmeticActionId } from './cosmetic-interactions';
import type { FolkId, QuarterSpeech } from './quarter-folk';

const INITIAL: WorldSnapshot = {
  player: WORLD.spawn,
  bip: WORLD.bipSpawn,
  zone: 'arrival',
  zoom: 0.95,
  following: true,
  bipFollowing: false,
  metrics: { fps: 0, frameP95: 0, renderP95: 0, sprites: 0, textureBytes: 0 },
};
interface Options {
  onCosmeticCue?(action: CosmeticActionId, current: () => boolean, targetId: string): void;
  /** Resolves one of LIA's own remarks in the active locale. */
  quip?(key: string): string | null;
  /** Writes LIA's remarks for its next stops; absent, the authored lines speak. */
  remarks?: WorldRemarkSource;
  season?: Season;
  onActingState?(state: WorldActingState): void;
  conversationOpen?: boolean;
  acting?: WorldActingSource;
  privateSignals?: readonly PrivateSignalPresentation[];
  speech?: WorldSpeech;
  onInteract?: () => void;
  /** A character of the quarter greeted the person: who, for its cue. */
  onGreeting?(id: FolkId): void;
  /** How loud the street musician is heard where the person stands: 0 out of earshot. */
  onAudience?(level: number): void;
  scene?: SceneHost;
  home?: HomeSkin | null;
  atmosphere?: Atmosphere;
  driver?: WorldDriver;
  ownerId: string;
  player: string;
  bip: string;
  quarter?: string;
  /** What the quarter says, in the language it speaks: a setter, never a new scene. */
  quarterSpeech: QuarterSpeech;
  theatre?: string;
  reducedMotion: boolean;
  paused: boolean;
  quality: Quality;
  showRoute?: boolean;
}

export function useWorldRuntime({
  onCosmeticCue,
  quip,
  remarks,
  season = 'neutral',
  onActingState,
  conversationOpen = false,
  acting,
  privateSignals,
  ownerId,
  player,
  bip,
  quarter,
  quarterSpeech,
  theatre,
  reducedMotion,
  paused,
  quality,
  driver,
  home,
  atmosphere,
  onInteract,
  onGreeting,
  onAudience,
  speech,
  scene,
  showRoute = true,
}: Options) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const cosmeticCue = useEffectEvent(
    (action: CosmeticActionId, current: () => boolean, targetId: string) =>
      onCosmeticCue?.(action, current, targetId)
  );
  const remark = useEffectEvent((key: string) => quip?.(key) ?? null);
  const runtimeRef = useRef<WorldRuntime | null>(null);
  const remarkLot = useEffectEvent(() => remarks?.lotSize ?? 0);
  const askRemarks = useEffectEvent((places: string[], scene: RemarkScene) => {
    const runtime = runtimeRef.current;
    // The answer goes back to the scene that asked; a scene replaced meanwhile gets none.
    const offer = (lines: Readonly<Record<string, string>>) => {
      if (runtime && runtimeRef.current === runtime) runtime.offerRemarks(lines);
    };
    void (remarks?.write(places, scene) ?? Promise.resolve({})).then(offer, () => offer({}));
  });
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const [snapshot, setSnapshot] = useState(INITIAL);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const publishActing = useEffectEvent((state: WorldActingState) => onActingState?.(state));
  const greeting = useEffectEvent((id: FolkId) => onGreeting?.(id));
  const audience = useEffectEvent((level: number) => onAudience?.(level));
  // Every visual setter must reach a replacement runtime, including a new scene port.
  const binding = useMemo(
    () => ({
      ownerId,
      player,
      bip,
      quarter,
      theatre,
      driver,
      onInteract,
      scene,
      speech,
      attempt,
      isCurrent,
    }),
    [ownerId, player, bip, quarter, theatre, driver, onInteract, scene, speech, attempt, isCurrent]
  );

  useEffect(() => {
    const { player, bip, quarter, theatre, driver, onInteract, scene, speech, isCurrent } = binding;
    const canvas = canvasRef.current;
    if (!canvas) return;
    let active = true;
    try {
      const runtime = createRuntime(canvas, WORLD, {
        onInteract,
        onGreeting: greeting,
        onAudience: audience,
        speech,
        scene,
        onCosmeticCue: cosmeticCue,
        quip: remark,
        writer: {
          get lotSize() {
            return remarkLot();
          },
          ask: askRemarks,
        },
        // A fresh day each visit; nothing about it is stored or shared.
        seed: (Date.now() ^ Math.floor(performance.now() * 1000)) >>> 0,
        driver,
        labels: { player, bip, quarter, theatre },
        reducedMotion: false,
        onSnapshot: value => {
          if (active && isCurrent()) {
            setSnapshot(value);
            publishActing(value.acting ?? 'idle');
          }
        },
        onFailure: () => {
          if (active && isCurrent()) setFailed(true);
        },
      });
      runtimeRef.current = runtime;
      return () => {
        active = false;
        runtimeRef.current = null;
        runtime.destroy();
      };
    } catch {
      queueMicrotask(() => {
        if (active && isCurrent()) setFailed(true);
      });
      return () => {
        active = false;
      };
    }
  }, [binding]);
  useEffect(() => {
    runtimeRef.current?.setPaused(paused);
  }, [paused, binding]);
  useEffect(() => {
    runtimeRef.current?.setReducedMotion(reducedMotion);
  }, [reducedMotion, binding]);
  useEffect(() => {
    runtimeRef.current?.setQuality(quality);
  }, [quality, binding]);
  useEffect(() => {
    runtimeRef.current?.setHome(home ?? null);
  }, [home, binding]);
  useEffect(() => {
    runtimeRef.current?.setAtmosphere(atmosphere ?? NEUTRAL_ATMOSPHERE);
  }, [atmosphere, binding]);
  useEffect(() => {
    runtimeRef.current?.setRouteVisible(showRoute);
  }, [showRoute, binding]);
  useEffect(() => {
    runtimeRef.current?.setPrivateSignals(privateSignals ?? []);
  }, [privateSignals, binding]);
  useEffect(() => {
    runtimeRef.current?.setActingSource(acting);
  }, [acting, binding]);
  useEffect(() => {
    runtimeRef.current?.setConversationOpen(conversationOpen);
  }, [conversationOpen, binding]);
  useEffect(() => {
    runtimeRef.current?.setSeason(season);
  }, [season, binding]);
  useEffect(() => {
    runtimeRef.current?.setQuarter(quarterSpeech);
  }, [quarterSpeech, binding]);

  const command = useCallback(
    (action: (runtime: WorldRuntime) => void) => {
      const runtime = runtimeRef.current;
      if (runtime && isCurrent()) action(runtime);
    },
    [isCurrent]
  );
  const focusScene = useCallback(() => {
    if (isCurrent()) canvasRef.current?.focus();
  }, [isCurrent]);
  return {
    focusScene,
    canvasRef,
    snapshot,
    failed,
    retry: () => {
      setFailed(false);
      setAttempt(value => value + 1);
    },
    command,
  };
}
