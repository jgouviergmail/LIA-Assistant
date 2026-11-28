/**
 * Where every response is painted. An object that was poked answers in three places: on
 * the floor under the scene (a pool of light), beside itself in its own depth layer (what
 * comes out of it), and in the air over everybody (what flies off after someone). This
 * module only routes: each turn is drawn by the module that owns it.
 */
import type { CosmeticFrame } from '../cosmetic-effects';
import { project } from '../geometry';
import { NUDGES } from '../prop-antics';
import type { Season } from '../season';
import type { Point, WorldProp } from '../types';
import { paintBurst } from './antic-bursts';
import { paintGardenTurn, paintSwarm } from './antics-garden';
import { paintJack, paintLimelightBeam, paintLimelightPool } from './antics-stage';
import { paintMoleAnswer } from './whimsy';

/** Under reduced motion a response holds one telling frame instead of playing. */
const HELD: Partial<Record<CosmeticFrame['action'], number>> = {
  mole: 0.5,
  trunk: 0.5,
  scarecrow: 0.46,
  boat: 0.28,
  birdbath: 0.2,
  vegetable: 0.5,
  garland: 0.3,
  tree: 0.3,
  spotlight: 0.5,
  hive: 0.12,
};
/** The frame a response shows: its own, or the one it holds under reduced motion. */
export function heldFrame(frame: CosmeticFrame, reduced: boolean): CosmeticFrame | null {
  if (!reduced) return frame;
  const phase = HELD[frame.action];
  return phase === undefined ? null : { ...frame, phase };
}
const centre = (prop: WorldProp, height = 0): Point =>
  project({ x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 }, height);
/** A stable seed for what flies off this object: the same poke always scatters alike. */
const seedOf = (prop: WorldProp) => prop.x * 3.1 + prop.y * 1.7;

export interface AnticScene {
  time: number;
  season: Season;
  reduced: boolean;
  /** Strength of the night, 0 by day. */
  night: number;
  /** Where whoever set a response off stands now. */
  quarry(frame: CosmeticFrame): Point;
}

/** What comes out of a poked object, painted over its own sprite in its own depth layer. */
export function paintAntic(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  frame: CosmeticFrame,
  scene: AnticScene
): void {
  if (frame.action === 'nudge') {
    const nudge = NUDGES[prop.kind];
    if (nudge)
      paintBurst(
        c,
        nudge.burst,
        centre(prop),
        centre(prop, prop.height * 0.85),
        frame.phase,
        seedOf(prop),
        scene.reduced
      );
    return;
  }
  const shown = heldFrame(frame, scene.reduced);
  if (!shown) return;
  const time = scene.reduced ? 0 : scene.time;
  if (shown.action === 'mole') paintMoleAnswer(c, prop, shown, time);
  else if (shown.action === 'trunk') paintJack(c, prop, shown);
  else if (shown.action === 'flamingo')
    paintBurst(c, 'stars', centre(prop), centre(prop, 1.25), shown.phase, seedOf(prop), false);
  else paintGardenTurn(c, prop, shown, time, scene.season);
}

/** What a response lays on the floor, under every object and everybody. */
export function paintAnticGround(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  frame: CosmeticFrame,
  scene: AnticScene
): void {
  const shown = heldFrame(frame, scene.reduced);
  if (shown?.action === 'spotlight')
    paintLimelightPool(c, prop, shown, scene.quarry(frame), scene.night);
}

/** What a response sends through the air, over every object and everybody. */
export function paintAnticAir(
  c: CanvasRenderingContext2D,
  prop: WorldProp,
  frame: CosmeticFrame,
  scene: AnticScene
): void {
  const shown = heldFrame(frame, scene.reduced);
  if (!shown) return;
  if (shown.action === 'hive')
    paintSwarm(c, prop, shown, scene.quarry(frame), scene.time, scene.reduced);
  else if (shown.action === 'spotlight')
    paintLimelightBeam(c, prop, shown, scene.quarry(frame), scene.night);
}
