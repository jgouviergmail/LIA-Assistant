import { describe, expect, it } from 'vitest';
import { heldFrame } from '../art/antics';
import {
  SWARM,
  crowAt,
  fishLeap,
  garlandChase,
  moleAnswer,
  sideOf,
  swarmBee,
  windfallAt,
} from '../art/antics-garden';
import { LIMELIGHT_REACH, jackAt, limelightAt } from '../art/antics-stage';
import { frogStartled, pinwheelFlick } from '../art/garden-life';
import {
  PLANE_EVERY,
  SAUCER_EVERY,
  SAUCER_SECONDS,
  abductedMotion,
  paperPlaneAt,
  saucerAt,
  saucerVisit,
} from '../art/sky-visitors';
import { duckRocked, rivalSnailAt, snailAt, SNAIL_SECONDS } from '../art/whimsy';
import { FISHING_IMPACT } from '../decor-presentation';
import type { CosmeticFrame } from '../cosmetic-effects';
import { cosmeticDuration } from '../cosmetic-effects';
import { COSMETIC_ACTIONS } from '../cosmetic-interactions';
import { WORLD, groundAt } from '../definition';
import { STILL } from '../prop-antics';
import type { WorldProp } from '../types';

const PHASES = Array.from({ length: 201 }, (_, index) => index / 200);
const frame = (action: CosmeticFrame['action'], phase: number, extra = {}): CosmeticFrame => ({
  id: 'x',
  action,
  point: { x: 20, y: 20 },
  elevation: 1,
  phase,
  ...extra,
});

describe('the turns of the garden', () => {
  it('brings the mole up, has it look both ways, blow a raspberry, and go', () => {
    expect(moleAnswer(0, 1, 0).up).toBe(0);
    expect(moleAnswer(1, 1, 0).up).toBe(0);
    const looking = [0.14, 0.18, 0.22, 0.26].map(phase => moleAnswer(phase, 1, 0).look);
    expect(Math.min(...looking)).toBeLessThan(-0.5);
    expect(Math.max(...looking)).toBeGreaterThan(0.5);
    // The raspberry is aimed at whoever disturbed it, and held a good while.
    for (const side of [1, -1] as const) {
      const rude = moleAnswer(0.5, side, 0);
      expect(rude).toMatchObject({ up: 1, look: side, tongue: 1 });
    }
    expect(moleAnswer(0.2, 1, 0).tongue).toBe(0);
    expect(moleAnswer(0.85, 1, 0).tongue).toBe(0);
    for (const phase of PHASES) {
      const show = moleAnswer(phase, -1, 3);
      expect(show.up).toBeGreaterThanOrEqual(0);
      expect(show.up).toBeLessThanOrEqual(1);
    }
  });

  it('says on which side of an object its tormentor stands', () => {
    // To the screen's right is +x or -y in the world.
    expect(sideOf(frame('mole', 0.5, { origin: { x: 22, y: 20 } }))).toBe(1);
    expect(sideOf(frame('mole', 0.5, { origin: { x: 20, y: 22 } }))).toBe(-1);
    expect(sideOf(frame('mole', 0.5))).toBe(1);
  });

  it('lands the crow on the hat, lets it caw twice, and sends it off the other way', () => {
    const arriving = crowAt(0.05),
      leaving = crowAt(0.95);
    expect(arriving.flying && arriving.x > 20 && arriving.y < 0).toBe(true);
    expect(leaving.flying && leaving.x < -20 && leaving.y < 0).toBe(true);
    const perched = PHASES.filter(phase => !crowAt(phase).flying);
    expect(perched.length).toBeGreaterThan(100);
    for (const phase of perched) expect(crowAt(phase)).toMatchObject({ x: 0, y: 0 });
    // Two caws, a silence between them.
    expect(crowAt(0.36).caw).toBeGreaterThan(0.9);
    expect(crowAt(0.47).caw).toBe(0);
    expect(crowAt(0.58).caw).toBeGreaterThan(0.9);
    expect(crowAt(0.75).caw).toBe(0);
  });

  it('jumps one fish over the boat, then a smaller one back', () => {
    expect(fishLeap(0.05)).toBeNull();
    expect(fishLeap(0.28)).toMatchObject({ small: false });
    expect(fishLeap(0.49)).toBeNull();
    expect(fishLeap(0.66)).toMatchObject({ small: true });
    expect(fishLeap(0.9)).toBeNull();
    for (const phase of PHASES) {
      const leap = fishLeap(phase);
      if (leap) expect(leap.along > 0 && leap.along < 1).toBe(true);
    }
  });

  it('drops one windfall from a shaken tree: it falls, bounces twice and lies still', () => {
    expect(windfallAt(0.05)).toBeNull();
    const falling = [0.15, 0.25, 0.35].map(phase => windfallAt(phase)!.fall);
    expect(falling).toEqual([...falling].sort((a, b) => a - b));
    expect(windfallAt(0.39)!.bounce).toBe(0);
    expect(windfallAt(0.48)!).toMatchObject({ fall: 1 });
    expect(windfallAt(0.48)!.bounce).toBeGreaterThan(0.5);
    expect(windfallAt(0.56)!.bounce).toBeCloseTo(0, 1);
    expect(windfallAt(0.64)!.bounce).toBeLessThan(windfallAt(0.48)!.bounce);
    expect(windfallAt(0.8)).toEqual({ fall: 1, bounce: 0 });
  });

  it('runs the festoon three times along its bulbs, then flashes them all twice', () => {
    const count = 17;
    for (let bulb = 0; bulb < count; bulb++) {
      const lit = PHASES.filter(phase => phase < 0.84 && garlandChase(phase, bulb, count) > 0.9);
      // Each bulb is the head of the chase three separate times.
      const runs = lit.filter((phase, index) => index === 0 || phase - lit[index - 1] > 0.05);
      expect(runs.length, 'bulb ' + bulb).toBe(3);
    }
    const flash = PHASES.filter(phase => phase > 0.84).map(phase => garlandChase(phase, 4, count));
    expect(Math.max(...flash)).toBeGreaterThan(0.95);
    expect(new Set(PHASES.map(phase => garlandChase(phase, 0, count) >= 0)).has(false)).toBe(false);
    // In the flash every bulb is alike.
    expect(garlandChase(0.9, 0, count)).toBe(garlandChase(0.9, 11, count));
  });

  it('sends the whole swarm out to its quarry and brings every bee home', () => {
    for (let bee = 0; bee < SWARM; bee++) {
      expect(swarmBee(0, 3, bee).out).toBe(0);
      expect(swarmBee(1, 3, bee).out).toBe(0);
      expect(swarmBee(0.5, 3, bee).out).toBe(1);
      for (const time of [0, 1.3, 7.7]) {
        const at = swarmBee(0.5, time, bee);
        // It circles a head: never far from it, never a straight line.
        expect(Math.hypot(at.x, at.y)).toBeLessThan(20);
      }
    }
    // They leave one after another, not as one block.
    const early = Array.from({ length: SWARM }, (_, bee) => swarmBee(0.16, 0, bee).out);
    expect(new Set(early.map(out => out.toFixed(2))).size).toBeGreaterThan(SWARM / 2);
  });

  it('startles the frog off its leaf at once, and flicks the pinwheel a whole number of turns', () => {
    expect(frogStartled(0.01).state).toBe('leaping');
    expect(frogStartled(0.5).state).toBe('under');
    expect(frogStartled(0.9).state).toBe('climbing');
    for (const phase of PHASES.slice(0, -1)) {
      const frog = frogStartled(phase);
      expect(frog.phase >= 0 && frog.phase <= 1).toBe(true);
    }
    const end = pinwheelFlick(1);
    expect(end.blur).toBe(0);
    // It ends exactly where the breeze alone would have it: nothing jumps afterwards.
    expect((end.angle / (Math.PI * 2)) % 1).toBeCloseTo(0, 9);
    expect(pinwheelFlick(0.1).blur).toBeGreaterThan(0.5);
    const angles = PHASES.map(phase => pinwheelFlick(phase).angle);
    expect(angles).toEqual([...angles].sort((a, b) => a - b));
  });

  it('rocks the rubber duck when a cast lands near it, and not a moment before', () => {
    expect(duckRocked(undefined)).toBe(0);
    for (const phase of [0, FISHING_IMPACT / 2, FISHING_IMPACT]) expect(duckRocked(phase)).toBe(0);
    expect(duckRocked(FISHING_IMPACT + 0.15)).toBeCloseTo(1, 5);
    expect(duckRocked(FISHING_IMPACT + 0.05)).toBeGreaterThan(0.3);
    for (const phase of [FISHING_IMPACT + 0.3, 0.9, 1]) expect(duckRocked(phase)).toBe(0);
    for (const phase of PHASES) expect(duckRocked(phase)).toBeGreaterThanOrEqual(0);
  });

  it('lets the rival snail lead the race and never win it', () => {
    for (let time = 0; time < SNAIL_SECONDS; time += 3) {
      expect(rivalSnailAt(time)).toBeLessThanOrEqual(0.9);
      if (snailAt(time) < 0.7) expect(rivalSnailAt(time)).toBeGreaterThanOrEqual(snailAt(time));
    }
    expect(rivalSnailAt(SNAIL_SECONDS * 0.99)).toBeLessThan(snailAt(SNAIL_SECONDS * 0.99));
  });
});

describe('the turns of the little theatre', () => {
  it('springs the jack out with the overshoot of a real spring, and folds it back', () => {
    expect(jackAt(0.03).out).toBe(0);
    const peak = Math.max(...PHASES.map(phase => jackAt(phase).out));
    expect(peak).toBeGreaterThan(1.1);
    expect(peak).toBeLessThan(1.45);
    expect(jackAt(0.6).out).toBeCloseTo(1, 2);
    expect(jackAt(1).out).toBe(0);
    for (const phase of PHASES) {
      const jack = jackAt(phase);
      expect(jack.out).toBeGreaterThanOrEqual(0);
      expect(Math.abs(jack.lean)).toBeLessThanOrEqual(5 * 1.45);
    }
  });

  it('swings the limelight to whoever asked, follows them, and gives up beyond its reach', () => {
    const lamp: WorldProp = {
      id: 'spot',
      kind: 'spotlight',
      x: 10,
      y: 10,
      width: 0.5,
      depth: 0.5,
      height: 1.9,
      tone: 'clay',
      blocking: true,
    };
    const stand = { x: 10.25, y: 10.25 };
    const near = { x: 13, y: 12 };
    // It starts on the stage it normally lights, and is on its quarry within a second.
    const start = limelightAt(lamp, frame('spotlight', 0.001), near);
    expect(start.at.y).toBeLessThan(stand.y - 2);
    expect(start.glow).toBeLessThan(0.1);
    expect(limelightAt(lamp, frame('spotlight', 0.2), near)).toEqual({ at: near, glow: 1 });
    // The quarry moves: the pool moves with it.
    expect(limelightAt(lamp, frame('spotlight', 0.5), { x: 8, y: 14 }).at).toEqual({ x: 8, y: 14 });
    // Too far, the pool stops at the end of the beam, on the line to its quarry.
    const far = limelightAt(lamp, frame('spotlight', 0.5), { x: 60, y: 10.25 });
    expect(Math.hypot(far.at.x - stand.x, far.at.y - stand.y)).toBeCloseTo(LIMELIGHT_REACH, 6);
    expect(far.at.y).toBeCloseTo(stand.y, 6);
    expect(limelightAt(lamp, frame('spotlight', 0.999), near).glow).toBeLessThan(0.05);
  });
});

describe('what crosses the air', () => {
  it('brings the saucer in, lights its beam, takes the flamingo up and puts it back', () => {
    const arriving = saucerAt(0.02),
      working = saucerAt(0.55),
      leaving = saucerAt(0.97);
    expect(arriving.x > 100 && arriving.y < -80 && arriving.beam === 0).toBe(true);
    expect(Math.abs(working.x) < 1 && Math.abs(working.y) < 3).toBe(true);
    expect(working).toMatchObject({ beam: 1, lift: 1 });
    expect(leaving.x < -100 && leaving.beam === 0 && leaving.lift === 0).toBe(true);
    // The flamingo never leaves the ground without the beam on it.
    for (const phase of PHASES) {
      const saucer = saucerAt(phase);
      if (saucer.lift > 0) expect(saucer.beam, 'phase ' + phase).toBe(1);
    }
    expect(abductedMotion(0.1)).toBe(STILL);
    expect(abductedMotion(0.55).y).toBeCloseTo(-34, 5);
    const down = abductedMotion(0.995);
    expect(down.y).toBeCloseTo(0, 5);
    expect(Math.abs(down.turn)).toBeLessThan(0.01);
    expect(down.sx).toBeCloseTo(1, 5);
  });

  it('visits by itself now and then, for exactly as long as a called visit', () => {
    expect(cosmeticDuration('saucer')).toBe(SAUCER_SECONDS * 1000);
    // Nobody is abducted on arrival.
    for (let time = 0; time < 60; time += 0.5) expect(saucerVisit(time)).toBeNull();
    let visits = 0,
      seconds = 0,
      inside = false;
    for (let time = 0; time < SAUCER_EVERY * 3; time += 0.25) {
      const phase = saucerVisit(time);
      if (phase !== null) {
        expect(phase >= 0 && phase < 1).toBe(true);
        seconds += 0.25;
        if (!inside) visits++;
      }
      inside = phase !== null;
    }
    expect(visits).toBe(3);
    expect(seconds / visits).toBeCloseTo(SAUCER_SECONDS, 0);
    expect(saucerVisit(Number.NaN)).toBeNull();
    expect(saucerVisit(-5)).toBeNull();
  });

  it('throws a paper plane from the roof now and then, and lands it on the lawn', () => {
    const landings = new Set<string>();
    for (let flight = 0; flight < 8; flight++) {
      const start = flight * PLANE_EVERY;
      expect(paperPlaneAt(start + 1)).toBeNull();
      const thrown = paperPlaneAt(start + 9.2)!;
      expect(thrown.z).toBeGreaterThan(2.5);
      expect(thrown.landed).toBe(false);
      let previous = thrown.z;
      for (let time = start + 9.2; time < start + 17; time += 0.2) {
        const plane = paperPlaneAt(time)!;
        expect(plane.z).toBeGreaterThanOrEqual(0);
        // It may stall and lift a little, never climb back to the roof.
        expect(plane.z).toBeLessThan(previous + 0.4);
        previous = plane.z;
        expect(plane.x > 0 && plane.x < WORLD.width && plane.y > 0 && plane.y < WORLD.height).toBe(
          true
        );
      }
      const down = paperPlaneAt(start + 20)!;
      expect(down).toMatchObject({ landed: true, z: 0, alpha: 1 });
      expect(groundAt(WORLD, Math.floor(down.x), Math.floor(down.y))).toBe('grass');
      landings.add(Math.round(down.x) + ':' + Math.round(down.y));
      expect(paperPlaneAt(start + 32.5)!.alpha).toBeLessThan(0.3);
      expect(paperPlaneAt(start + 40)).toBeNull();
    }
    // It does not come down in the same place every time.
    expect(landings.size).toBeGreaterThan(2);
    expect(paperPlaneAt(Number.NaN)).toBeNull();
  });
});

describe('reduced motion', () => {
  it('holds one telling frame of a turn, or nothing at all', () => {
    const playing = frame('trunk', 0.07);
    expect(heldFrame(playing, false)).toBe(playing);
    expect(heldFrame(playing, true)).toMatchObject({ action: 'trunk', phase: 0.5 });
    // The jack is out in the frame that is held, and the mole is up.
    expect(jackAt(heldFrame(playing, true)!.phase).out).toBeGreaterThan(0.9);
    expect(moleAnswer(heldFrame(frame('mole', 0.01), true)!.phase, 1, 0).up).toBe(1);
    // What is only movement shows nothing when nothing may move.
    expect(heldFrame(frame('gnome', 0.3), true)).toBeNull();
    expect(heldFrame(frame('flamingo', 0.3), true)).toBeNull();
  });

  it('gives every response a duration of its own, long enough to be seen', () => {
    for (const action of COSMETIC_ACTIONS) {
      expect(cosmeticDuration(action), action).toBeGreaterThanOrEqual(1300);
      expect(cosmeticDuration(action), action).toBeLessThanOrEqual(8000);
    }
  });
});
