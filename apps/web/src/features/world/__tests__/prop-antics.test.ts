import { describe, expect, it } from 'vitest';
import type { CosmeticFrame } from '../cosmetic-effects';
import { COSMETIC_ACTIONS, cosmeticPropTarget } from '../cosmetic-interactions';
import { WORLD } from '../definition';
import {
  BRUSHES,
  NUDGES,
  STILL,
  boatHeave,
  brushMotion,
  gnomeTopple,
  onTreeTrunk,
  reactionMotion,
  treeShake,
  type Motion,
} from '../prop-antics';
import { project } from '../geometry';
import { treeStature, treeStyleOf } from '../tree-catalogue';
import type { PropKind, WorldProp } from '../types';

const PHASES = Array.from({ length: 199 }, (_, index) => (index + 1) / 200);
const prop = (kind: PropKind, height = 1): WorldProp => ({
  id: kind,
  kind,
  x: 10,
  y: 10,
  width: 1,
  depth: 1,
  height,
  tone: 'sage',
  blocking: false,
});
const frame = (action: CosmeticFrame['action'], phase: number): CosmeticFrame => ({
  id: 'x',
  action,
  point: { x: 10.5, y: 10.5 },
  elevation: 0.5,
  phase,
});
const numbers = (motion: Motion) => Object.values(motion);
/** How far a motion carries the sprite from where it was painted, in rough pixels. */
const travel = (motion: Motion, tall = 40) =>
  Math.hypot(motion.x, motion.y) + (Math.abs(motion.turn) + Math.abs(motion.lean)) * tall;

describe('how a poked object moves', () => {
  it('holds still before its response, after it, and with none', () => {
    for (const action of COSMETIC_ACTIONS)
      for (const phase of [0, 1, -0.2, 1.4])
        expect(reactionMotion(prop('rock'), frame(action, phase)), action).toBeNull();
    expect(reactionMotion(prop('rock'), undefined)).toBeNull();
    expect(brushMotion(prop('tallgrass'), undefined)).toBeNull();
    expect(brushMotion(prop('tallgrass'), 0)).toBeNull();
    expect(brushMotion(prop('rock'), 0.4)).toBeNull();
  });

  it('moves every pokeable kind, within bounds, and brings it back to rest', () => {
    for (const kind of Object.keys(NUDGES) as PropKind[]) {
      let moved = 0;
      for (const phase of PHASES) {
        const motion = reactionMotion(prop(kind), frame('nudge', phase))!;
        expect(numbers(motion).every(Number.isFinite), kind).toBe(true);
        moved = Math.max(moved, travel(motion) + Math.abs(motion.sx - 1) + Math.abs(motion.sy - 1));
        expect(Math.abs(motion.x) + Math.abs(motion.y), kind).toBeLessThan(12);
        expect(Math.abs(motion.turn), kind).toBeLessThan(0.5);
        expect(Math.abs(motion.lean), kind).toBeLessThan(0.3);
        expect(motion.sy, kind).toBeGreaterThan(0.6);
      }
      expect(moved, kind).toBeGreaterThan(0.1);
      // The last frames are all but at rest: nothing snaps back when the response ends.
      const last = reactionMotion(prop(kind), frame('nudge', 0.995))!;
      expect(travel(last), kind).toBeLessThan(1.2);
      expect(Math.abs(last.sx - 1) + Math.abs(last.sy - 1), kind).toBeLessThan(0.08);
    }
    // A kind that is not pokeable stays where it is, whatever its frame says.
    expect(reactionMotion(prop('wall'), frame('nudge', 0.4))).toEqual(STILL);
  });

  it('leans a tall object less than a small one for the same push', () => {
    const peak = (height: number) =>
      Math.max(
        ...PHASES.map(phase =>
          Math.abs(reactionMotion(prop('costumerack', height), frame('nudge', phase))!.lean)
        )
      );
    expect(peak(1.9)).toBeLessThan(peak(0.7));
  });

  it('gives every pokeable and every brushable kind a place in the world', () => {
    const kinds = new Set(WORLD.props.map(item => item.kind));
    for (const kind of Object.keys(NUDGES) as PropKind[]) {
      expect(kinds.has(kind), kind).toBe(true);
      const found = WORLD.props.find(item => item.kind === kind && cosmeticPropTarget(item));
      expect(found && cosmeticPropTarget(found)?.action, kind).toMatch(/^(nudge|frog)$/);
    }
    for (const kind of Object.keys(BRUSHES) as PropKind[]) expect(kinds.has(kind), kind).toBe(true);
    // Every kind that answers a nudge says how.
    for (const item of WORLD.props)
      if (cosmeticPropTarget(item)?.action === 'nudge')
        expect(NUDGES[item.kind], item.kind).toBeDefined();
  });

  it('spins the flamingo a whole number of turns: it ends facing the way it faced', () => {
    const flamingo = prop('flamingo', 1.2);
    const flips = PHASES.filter(
      phase => reactionMotion(flamingo, frame('flamingo', phase))!.sx < 0
    ).length;
    expect(flips).toBeGreaterThan(30);
    for (const phase of [0.63, 0.8, 0.99])
      expect(reactionMotion(flamingo, frame('flamingo', phase))!.sx).toBeCloseTo(1, 5);
    expect(Math.abs(reactionMotion(flamingo, frame('flamingo', 0.995))!.turn)).toBeLessThan(0.01);
  });

  it('lays the gnome flat, keeps it perfectly still there, and stands it up again', () => {
    expect(Math.abs(gnomeTopple(0.04).turn)).toBeLessThan(0.1);
    for (const phase of [0.4, 0.5, 0.6, 0.7]) {
      // Statues do not breathe: once down, it does not move at all.
      expect(gnomeTopple(phase).turn).toBeCloseTo(1.5, 2);
      expect(gnomeTopple(phase).y).toBe(0);
    }
    expect(gnomeTopple(0.78).y).toBeLessThan(-4);
    expect(Math.abs(gnomeTopple(0.995).turn)).toBeLessThan(0.02);
    const turns = PHASES.map(phase => gnomeTopple(phase).turn);
    expect(Math.max(...turns)).toBeLessThanOrEqual(1.5 + 1e-9);
  });

  it('shakes a tree and heaves a boat hard at first, then lets them settle', () => {
    expect(Math.max(...PHASES.map(phase => Math.abs(treeShake(phase))))).toBeGreaterThan(0.02);
    expect(Math.max(...PHASES.map(phase => Math.abs(treeShake(phase))))).toBeLessThan(0.06);
    expect(Math.abs(treeShake(0.97))).toBeLessThan(0.001);
    expect(treeShake(0)).toBe(0);
    expect(Math.max(...PHASES.map(boatHeave))).toBeGreaterThan(5);
    expect(boatHeave(0.99)).toBeCloseTo(1, 2);
    expect(boatHeave(0)).toBe(1);
  });

  it('bends what is brushed past half as far as what is poked', () => {
    const grass = prop('tallgrass', 1);
    const brushed = Math.max(...PHASES.map(phase => Math.abs(brushMotion(grass, phase)!.lean)));
    const poked = Math.max(
      ...PHASES.map(phase => Math.abs(reactionMotion(grass, frame('nudge', phase))!.lean))
    );
    expect(brushed).toBeGreaterThan(0.02);
    expect(brushed).toBeLessThan(poked * 0.6);
    const cap = brushMotion(prop('mushrooms', 0.3), 0.1)!;
    expect(cap.sy).not.toBe(1);
    expect(Math.abs(cap.sy - 1)).toBeLessThan(0.2);
  });
});

describe('a tree is shaken by its trunk', () => {
  it('answers a click low on the tree, and leaves its crown to whoever walks behind it', () => {
    for (const tree of WORLD.props.filter(prop => prop.kind === 'tree').slice(0, 12)) {
      const foot = project({ x: tree.x + tree.width / 2, y: tree.y + tree.depth / 2 });
      const { tall } = treeStature(treeStyleOf(tree));
      expect(onTreeTrunk(tree, { x: foot.x, y: foot.y - 4 }), tree.id).toBe(true);
      expect(onTreeTrunk(tree, { x: foot.x, y: foot.y - tall * 0.3 }), tree.id).toBe(true);
      expect(onTreeTrunk(tree, { x: foot.x, y: foot.y - tall * 0.6 }), tree.id).toBe(false);
      expect(onTreeTrunk(tree, { x: foot.x, y: foot.y - tall * 0.95 }), tree.id).toBe(false);
    }
  });
});
