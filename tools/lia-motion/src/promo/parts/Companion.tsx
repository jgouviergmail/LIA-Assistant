/**
 * A companion of the product, played by the product's own rig.
 *
 * Rendering: the real face (`@/components/eyes` EyesFace, hybrid skin) at its
 * NATIVE size, never a scaled bitmap: the skin is em-based, so the frame size
 * is a font size; the body is the reviewed original at 1024 px
 * (`public/promo/companions`, provenance beside it) instead of the 192 px the
 * application ships for its widget, so a 400 px companion stays sharp.
 *
 * Motion: the rig runtime (`rig/runtime.ts` createEyeRig) — springs, arrival
 * scripts, squash and stretch, the mouth's made-up speech — stepped at 60 Hz
 * from the script's origin to the frame shown. It is deterministic (seeded
 * entropy), so any frame renders the same in any order; an incremental cache
 * keeps a sequential render linear. The host's part (blinks, small saccades)
 * is scripted here the way the product's behaviour hook does it, and a face
 * that speaks holds its gaze on the person (owner rule 2026-11-14).
 */
import React, { useLayoutEffect, useRef, type CSSProperties } from 'react';
import { staticFile } from 'remotion';
import { EyesFace } from '@/components/eyes/EyesFace';
import { createEyeRig, type EyeRig } from '@/components/eyes/rig/runtime';
import { createRigWriter } from '@/components/eyes/rig/apply';
import { blinkTapes, tapesForGesture } from '@/components/eyes/rig/gestures';
import { nodTapes } from '@/components/eyes/rig/delivery';
import type { SketchName } from '@/components/eyes/rig/sketches';
import { idleFamilyFor, type EyeExpression, type Gaze, type IdleGesture } from '@/components/eyes/expression-engine';
import '@/styles/eyes.css';

export type CompanionCharacter = 'bip' | 'boulon' | 'lumen' | 'moss' | 'nimbo' | 'orbit' | 'oscar';
type Variant = 'female' | 'male';

/** One instruction of a performance, at a frame counted from the script's origin. */
export type CompanionCue =
  | { at: number; expression: EyeExpression; emphasis?: number }
  | { at: number; gaze: Gaze | null }
  | { at: number; gesture: IdleGesture; scale?: number }
  | { at: number; nod: number }
  | { at: number; scene: SketchName };

const STEP_MS = 1000 / 60;
/** The face frame is 2.6em of the skin's font size (`.lia-spirit-rig`). */
const FRAME_EM = 2.6;

function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return h >>> 0;
}

/**
 * The host's part of the performance, as frames: spontaneous blinks every 2.6
 * to 4.4 s (one in five doubled) and small saccades around the scripted aim.
 */
function hostLife(seed: number, horizon: number) {
  const random = seeded(seed ^ 0x9e3779b9);
  const blinks: number[] = [];
  for (let f = 40 + Math.floor(random() * 70); f < horizon; f += 156 + Math.floor(random() * 108)) {
    blinks.push(f);
    if (random() < 0.2) blinks.push(f + 17);
  }
  const saccades: Array<{ at: number; x: number; y: number }> = [];
  for (let f = 60 + Math.floor(random() * 50); f < horizon; f += 64 + Math.floor(random() * 66)) {
    saccades.push({ at: f, x: (random() - 0.5) * 0.24, y: (random() - 0.5) * 0.12 });
  }
  return { blinks: new Set(blinks), saccades };
}

type Simulation = { rig: EyeRig; at: number; key: string; aim: Gaze | null; expression: EyeExpression };
const SIMULATIONS = new Map<string, Simulation>();

function startSimulation(key: string, character: CompanionCharacter, cues: readonly CompanionCue[]): Simulation {
  const seed = hash(key);
  const first = cues.find((cue): cue is Extract<CompanionCue, { expression: EyeExpression }> => 'expression' in cue && cue.at <= 0);
  const expression = first?.expression ?? 'attentive';
  const rig = createEyeRig({
    initial: { expression, styleId: 'billes', family: idleFamilyFor(expression) },
    characterId: character,
    allowSleep: false,
    idleScale: 0.7,
    random: seeded(seed),
    lifeRandom: seeded(seed ^ 0x51de),
  });
  const firstAim = cues.find((cue): cue is Extract<CompanionCue, { gaze: Gaze | null }> => 'gaze' in cue && cue.at <= 0);
  const aim = firstAim ? firstAim.gaze : null;
  rig.setGaze(aim);
  rig.settle();
  return { rig, at: -1, key, aim, expression };
}

function applyCue(sim: Simulation, cue: CompanionCue) {
  const { rig } = sim;
  if ('expression' in cue) {
    sim.expression = cue.expression;
    rig.setPose({ expression: cue.expression, styleId: 'billes', family: idleFamilyFor(cue.expression), emphasis: cue.emphasis });
    // A face that speaks addresses the person: its gaze comes back and holds.
    if (cue.expression === 'speaking') rig.setGaze({ x: 0, y: 0 });
  } else if ('gaze' in cue) {
    sim.aim = cue.gaze;
    rig.setGaze(cue.gaze);
  } else if ('gesture' in cue) rig.play(...tapesForGesture(cue.gesture, cue.scale ?? 1));
  else if ('nod' in cue) rig.play(...nodTapes(0, cue.nod));
  else rig.playScene(cue.scene);
}

/** Channel values of the performance at `frame` (deterministic, cached). */
function performAt(id: string, character: CompanionCharacter, cues: readonly CompanionCue[], frame: number) {
  const key = `${id}|${character}|${JSON.stringify(cues)}`;
  let sim = SIMULATIONS.get(id);
  if (!sim || sim.key !== key || sim.at > frame) {
    sim = startSimulation(key, character, cues);
    SIMULATIONS.set(id, sim);
  }
  const life = hostLife(hash(key), frame + 1);
  while (sim.at < frame) {
    sim.at += 1;
    for (const cue of cues) if (cue.at === sim.at) applyCue(sim, cue);
    const quiet = sim.expression === 'speaking' || sim.expression === 'thinking';
    if (life.blinks.has(sim.at)) sim.rig.play(...blinkTapes());
    const saccade = life.saccades.find((s) => s.at === sim!.at);
    if (saccade && !quiet) {
      const base = sim.aim ?? { x: 0, y: 0 };
      sim.rig.setGaze({ x: base.x + saccade.x, y: base.y + saccade.y });
    }
    sim.rig.step(STEP_MS);
  }
  return sim.rig.values();
}

export function Companion({
  id,
  character = 'bip',
  variant = 'male',
  frame,
  size,
  cues,
  style,
}: {
  /** Unique per on-screen instance: the simulation cache key. */
  id: string;
  character?: CompanionCharacter;
  variant?: Variant;
  /** Frames since the script's origin (negative holds the first pose). */
  frame: number;
  /** Face frame in pixels (the body overflows it by 13 %, as in the app). */
  size: number;
  cues: readonly CompanionCue[];
  style?: CSSProperties;
}) {
  const host = useRef<HTMLDivElement>(null);
  const scope = `promo-companion-${character}-${variant}`;
  const textures: Record<string, string> = {
    '--spirit-body-url': `promo/companions/${character}/${variant}/body.png`,
    '--spirit-eye-url': `avatars/spirit/v1/${variant}/eye.webp`,
    '--spirit-eye-right-url': `avatars/spirit/v1/${variant}/eye-right.webp`,
    '--spirit-iris-url': `avatars/spirit/v1/${variant}/iris.webp`,
    '--spirit-sclera-url': `avatars/spirit/v1/${variant}/sclera-mask.webp`,
    '--spirit-sclera-right-url': `avatars/spirit/v1/${variant}/sclera-mask-right.webp`,
  };
  const rules = Object.entries(textures)
    .map(([key, file]) => `${key}:url("${staticFile(file)}") !important`)
    .join(';');
  const local = Math.max(0, Math.round(frame));
  // The performance is a pure function of (script, frame); computing it here
  // lets the whole body lean toward where the eyes go, as a presenter does.
  const values = performAt(id, character, cues, local);
  const lean = values.gazeX;
  useLayoutEffect(() => {
    const element = host.current?.querySelector<HTMLElement>('.lia-eyes');
    if (!element) return;
    const writer = createRigWriter(element);
    writer.write(performAt(id, character, cues, local));
    return () => writer.dispose();
  }, [id, character, cues, local]);
  const initial = (cues.find((cue) => 'expression' in cue) as { expression: EyeExpression } | undefined)?.expression ?? 'attentive';
  return (
    <div ref={host} className={`promo-companion ${scope}`} style={{ position: 'relative', width: size, height: size, ...style }}>
      <style>{`.${scope} .lia-spirit-companion[data-spirit-companion='${variant}']{${rules}}
.promo-companion .lia-eyes--xl{font-size:var(--promo-companion-em)!important}
.promo-companion *{will-change:auto!important}`}</style>
      <div style={{ ['--promo-companion-em' as string]: `${size / FRAME_EM}px`, transform: `translateX(${(lean * size * 0.035).toFixed(2)}px) rotate(${(lean * 4.5).toFixed(2)}deg)`, transformOrigin: '50% 92%' }}>
        <EyesFace styleId={character} variant={variant} expression={initial} gaze={null} size="xl" animate={false} staticPose life={false} allowSleep={false} />
      </div>
    </div>
  );
}
