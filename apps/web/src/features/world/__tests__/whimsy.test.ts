import { afterEach, describe, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { WORLD, groundAt } from '../definition';
import { createCamera } from '../geometry';
import { LIFE_HOSTS } from '../art/object-motion';
import { LIA_HAUNTS, locateHaunt } from '../lia-life';
import { createSimulation } from '../simulation';
import {
  MOLE_EVERY,
  SHOOTING_STAR_EVERY,
  SNAIL_SECONDS,
  TUMBLEWEED_EVERY,
  moleAt,
  paintShootingStar,
  rubberDuckAt,
  shootingStarAt,
  snailAt,
  tumbleweedAt,
} from '../art/whimsy';

afterEach(() => vi.restoreAllMocks());

const ground = (x: number, y: number) => groundAt(WORLD, Math.floor(x), Math.floor(y));
const centre = (prop: { x: number; y: number; width: number; depth: number }) => ({
  x: prop.x + prop.width / 2,
  y: prop.y + prop.depth / 2,
});

describe('the small jokes follow the scene clock', () => {
  it('rolls the tumbleweed across the stage, then leaves the stage empty', () => {
    let last = -1;
    for (let time = 0; time <= 9; time += 0.25) {
      const roll = tumbleweedAt(time)!;
      expect(roll.along).toBeGreaterThanOrEqual(last);
      expect(roll.along).toBeLessThanOrEqual(1);
      expect(roll.hop).toBeGreaterThanOrEqual(0);
      last = roll.along;
    }
    expect(last).toBe(1);
    expect(tumbleweedAt(20)).toBeNull();
    expect(tumbleweedAt(TUMBLEWEED_EVERY + 1)).not.toBeNull();
    expect(tumbleweedAt(Number.NaN)).toEqual({ along: 0, hop: 0, turn: 0 });
  });

  it('lets the mole up for a look, and back under', () => {
    expect(moleAt(0)?.up).toBe(0);
    expect(moleAt(3)?.up).toBe(1);
    expect(moleAt(6.9)!.up).toBeLessThan(0.3);
    expect(moleAt(20)).toBeNull();
    expect(moleAt(MOLE_EVERY + 3)?.up).toBe(1);
    for (let time = 0; time < MOLE_EVERY; time += 0.1) {
      const mole = moleAt(time);
      if (!mole) continue;
      expect(mole.up).toBeGreaterThanOrEqual(0);
      expect(mole.up).toBeLessThanOrEqual(1);
      expect(Math.abs(mole.look)).toBeLessThanOrEqual(1);
    }
  });

  it('keeps the snail on its crossing and starts it again', () => {
    expect(snailAt(0)).toBe(0);
    expect(snailAt(SNAIL_SECONDS / 2)).toBeCloseTo(0.5);
    expect(snailAt(SNAIL_SECONDS + 3)).toBeCloseTo(3 / SNAIL_SECONDS);
    expect(snailAt(-1)).toBeGreaterThan(0.9);
    expect(snailAt(Number.NaN)).toBe(0);
  });

  it('keeps the rubber duck afloat, wherever it drifts', () => {
    const pond = WORLD.props.find(prop => prop.kind === 'pond')!;
    for (let time = 0; time < 600; time += 1.7) {
      const duck = rubberDuckAt(time);
      const at = { x: pond.x + duck.x * pond.width, y: pond.y + duck.y * pond.depth };
      expect(ground(at.x, at.y), `t=${time}`).toBe('water');
      expect(Math.abs(duck.bob)).toBeLessThan(0.02);
    }
    expect(rubberDuckAt(Number.NaN)).toEqual(rubberDuckAt(0));
  });

  it('draws one brief shooting star per cycle, somewhere new, inside the sky', () => {
    const seen = new Set<string>();
    for (let which = 0; which < 12; which++) {
      const start = which * SHOOTING_STAR_EVERY;
      const star = shootingStarAt(start + 0.4)!;
      expect(star.x).toBeGreaterThan(0);
      expect(star.x).toBeLessThan(1);
      expect(star.y).toBeGreaterThan(0);
      expect(star.y).toBeLessThan(0.4);
      seen.add(star.x.toFixed(2) + ':' + star.y.toFixed(2));
      expect(shootingStarAt(start + 2)).toBeNull();
    }
    expect(seen.size).toBeGreaterThan(8);
    expect(shootingStarAt(-1)).toBeNull();
    expect(shootingStarAt(Number.NaN)).toBeNull();
  });

  it('shows the shooting star by night only, and never under reduced motion', () => {
    const stroke = vi.fn();
    const c = canvasContext({ stroke });
    const camera = createCamera({ width: 800, height: 600 }, WORLD.spawn);
    paintShootingStar(c, camera, 'noon', 0.4, false);
    paintShootingStar(c, camera, 'night', 0.4, true);
    paintShootingStar(c, camera, 'night', 30, false);
    expect(stroke).not.toHaveBeenCalled();
    paintShootingStar(c, camera, 'night', 0.4, false);
    expect(stroke).toHaveBeenCalledTimes(1);
  });
});

describe('the small jokes stand where they can be seen', () => {
  it('hosts every small life on the object it was written for', () => {
    const byKey = new Map(WORLD.props.filter(prop => prop.key).map(prop => [prop.key, prop]));
    expect(byKey.get(LIFE_HOSTS.mole)?.kind).toBe('molehill');
    expect(byKey.get(LIFE_HOSTS.snail)?.kind).toBe('pathlight');
    expect(byKey.get(LIFE_HOSTS.laundry)?.kind).toBe('garland');
    // The snail sets off beside a walk it can cross.
    const post = byKey.get(LIFE_HOSTS.snail)!;
    expect(ground(post.x - 1.5, post.y + 0.85)).toBe('path');
  });

  it('plants the flamingo on the bank and the molehills on open lawn, under their sign', () => {
    const flamingo = WORLD.props.find(prop => prop.kind === 'flamingo')!;
    expect(flamingo.blocking).toBe(false);
    expect(ground(flamingo.x, flamingo.y)).toBe('grass');
    const pond = WORLD.props.find(prop => prop.kind === 'pond')!;
    expect(flamingo.x).toBeGreaterThan(pond.x - 2);
    expect(flamingo.x).toBeLessThan(pond.x + pond.width + 2);
    const hills = WORLD.props.filter(prop => prop.kind === 'molehill');
    expect(hills).toHaveLength(3);
    const sign = centre(WORLD.props.find(prop => prop.kind === 'nomolesign')!);
    for (const hill of hills) {
      expect(hill.blocking).toBe(false);
      const at = centre(hill);
      expect(ground(at.x, at.y)).toBe('grass');
      expect(Math.hypot(at.x - sign.x, at.y - sign.y)).toBeLessThan(2.6);
    }
  });

  it('gives LIA a detour by the flamingo and by the forbidden moles', () => {
    const sim = createSimulation(WORLD, 5);
    for (const id of ['flamingo', 'moles']) {
      const place = locateHaunt(
        sim,
        LIA_HAUNTS.find(haunt => haunt.id === id)!
      );
      expect(place?.stands.length, id).toBeGreaterThan(0);
    }
  });
});
