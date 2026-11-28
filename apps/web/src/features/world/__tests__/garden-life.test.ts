import { describe, expect, it } from 'vitest';
import { WORLD, groundAt } from '../definition';
import {
  beeAt,
  boatRock,
  dragonflyAt,
  duckAt,
  fireflyAt,
  frogAt,
  squirrelAt,
} from '../art/garden-life';
import { lawnBloom, lawnField, lawnTone } from '../art/lawn';
import { treeSway, windAt } from '../art/wind';

const pond = WORLD.props.find(prop => prop.kind === 'pond')!;

describe('the family on the pond', () => {
  it('stays on open water, glides then rests, and never jumps', () => {
    let moved = 0,
      rested = 0;
    for (let time = 0; time < 192; time += 0.25) {
      const duck = duckAt(time, 0);
      expect(groundAt(WORLD, Math.floor(pond.x + duck.x), Math.floor(pond.y + duck.y))).toBe(
        'water'
      );
      const next = duckAt(time + 0.25, 0);
      expect(Math.hypot(next.x - duck.x, next.y - duck.y)).toBeLessThan(0.2);
      if (duck.moving) moved++;
      else rested++;
    }
    // Nothing glides for ever: a third of the round is spent resting.
    expect(rested).toBeGreaterThan(moved / 3);
    expect(moved).toBeGreaterThan(rested);
  });

  it('keeps the ducklings in line behind their mother, also while they rest', () => {
    for (const time of [3, 20, 47, 71, 95]) {
      const family = [0, 1, 2, 3].map(follower => duckAt(time, follower));
      for (let i = 1; i < family.length; i++) {
        const gap = Math.hypot(family[i].x - family[i - 1].x, family[i].y - family[i - 1].y);
        expect(gap).toBeGreaterThan(0.2);
        expect(gap).toBeLessThan(0.6);
      }
      // Only the mother upends to feed.
      expect(family.slice(1).every(duck => duck.dabble === 0)).toBe(true);
    }
    expect(Math.max(...Array.from({ length: 96 }, (_, t) => duckAt(t, 0).dabble))).toBeGreaterThan(
      0.5
    );
  });
});

describe('small lives', () => {
  it("runs the frog's minute in order: sitting, leaping, under water, climbing back", () => {
    const states = Array.from({ length: 540 }, (_, i) => frogAt(i / 10).state);
    const order = states.filter((state, i) => state !== states[i - 1]);
    expect(order).toEqual(['sitting', 'leaping', 'under', 'climbing']);
    expect(states.filter(state => state === 'sitting').length).toBeGreaterThan(380);
    // The throat swells now and then, and only while it sits.
    expect(Array.from({ length: 400 }, (_, i) => frogAt(i / 10).croak).some(v => v > 0.9)).toBe(
      true
    );
    expect(frogAt(45).croak).toBe(0);
    expect(frogAt(54 + 3)).toEqual(frogAt(3));
  });

  it('holds a dragonfly on station between short darts', () => {
    let still = 0;
    for (let time = 0; time < 44; time += 0.1) {
      const a = dragonflyAt(time, 0),
        b = dragonflyAt(time + 0.1, 0);
      const step = Math.hypot(b.x - a.x, b.y - a.y);
      expect(step).toBeLessThan(0.5);
      if (step < 0.02) still++;
      expect(a.z).toBeGreaterThan(0.6);
    }
    expect(still).toBeGreaterThan(250);
    expect(dragonflyAt(5, 0)).not.toEqual(dragonflyAt(5, 1));
  });

  it('sends bees out from the hive and brings them home', () => {
    const reach = Array.from({ length: 600 }, (_, i) => {
      const bee = beeAt(i / 4, 1);
      return Math.hypot(bee.x - 0.4, bee.y - 0.9);
    });
    expect(Math.min(...reach)).toBeLessThan(0.15);
    expect(Math.max(...reach)).toBeGreaterThan(1);
    expect(Math.max(...reach)).toBeLessThan(3);
  });

  it('shows the squirrel for one short errand in a long absence', () => {
    const seen = Array.from({ length: 470 }, (_, i) => squirrelAt(i / 10));
    expect(seen.filter(frame => frame.visible).length).toBeLessThan(130);
    expect(squirrelAt(1).headDown).toBe(true);
    expect(squirrelAt(6)).toMatchObject({ height: 0, visible: true, headDown: false });
    expect(squirrelAt(30).visible).toBe(false);
    for (let i = 1; i < 120; i++)
      expect(Math.abs(seen[i].height - seen[i - 1].height)).toBeLessThan(0.08);
  });

  it('drifts fireflies inside their glade, above the turf, dark most of the time', () => {
    let lit = 0,
      total = 0;
    for (let glade = 0; glade < 9; glade++)
      for (let index = 0; index < 6; index++)
        for (let time = 0; time < 60; time += 1.5) {
          const fly = fireflyAt(time, glade, index);
          expect(fly.z).toBeGreaterThan(0.2);
          expect(fly.z).toBeLessThan(2);
          expect(fly.glow).toBeGreaterThanOrEqual(0);
          expect(fly.glow).toBeLessThanOrEqual(1);
          total++;
          if (fly.glow > 0.05) lit++;
        }
    expect(lit / total).toBeGreaterThan(0.1);
    expect(lit / total).toBeLessThan(0.45);
    expect(fireflyAt(10, 0, 0)).toEqual(fireflyAt(10, 0, 0));
  });

  it('rocks the moored boat within a pixel and a degree and a half', () => {
    for (let time = 0; time < 30; time += 0.3) {
      const rock = boatRock(time, 23.5);
      expect(Math.abs(rock.lift)).toBeLessThanOrEqual(0.9);
      expect(Math.abs(rock.tilt)).toBeLessThan(0.027);
    }
  });
});

describe('breeze and turf', () => {
  it('leans crowns by a bounded shear, in gusts that cross the plateau', () => {
    const samples = Array.from({ length: 800 }, (_, i) => windAt(30, 60, i / 4));
    expect(Math.max(...samples.map(Math.abs))).toBeLessThanOrEqual(1);
    // Calm between gusts: a good share of the time the air hardly moves.
    expect(samples.filter(value => Math.abs(value) < 0.2).length).toBeGreaterThan(200);
    expect(samples.some(value => Math.abs(value) > 0.6)).toBe(true);
    expect(windAt(30, 60, 12)).not.toBe(windAt(60, 30 + 40, 12));
    expect(windAt(Number.NaN, 0, 0)).toBe(0);
    // A willow gives more than an oak, a conifer less; none more than three pixels at its top.
    const at = (species: Parameters<typeof treeSway>[0]) =>
      Math.max(
        ...Array.from({ length: 400 }, (_, i) => Math.abs(treeSway(species, 30, 60, i / 2)))
      );
    expect(at('willow')).toBeGreaterThan(at('broadleaf'));
    expect(at('conifer')).toBeLessThan(at('broadleaf'));
    expect(at('willow') * 214).toBeLessThan(4.2);
  });

  it('drifts the tone of the lawn without a step between two cells', () => {
    let widest = 0;
    for (let y = 0; y < 84; y++)
      for (let x = 0; x < 97; x++) {
        const tone = lawnTone(x, y);
        expect(Math.abs(tone)).toBeLessThanOrEqual(1);
        widest = Math.max(
          widest,
          Math.abs(tone - lawnTone(x + 1, y)),
          Math.abs(tone - lawnTone(x, y + 1))
        );
      }
    // Neighbours differ by a fraction of the range: no tile edge can read as a line.
    expect(widest).toBeLessThan(0.4);
    expect(lawnField(3, 4, 6, 1)).toBe(lawnField(3, 4, 6, 1));
    const blooms = [0, 0, 0];
    for (let y = 0; y < 84; y++) for (let x = 0; x < 98; x++) blooms[lawnBloom(x, y)]++;
    // Wild flowers gather in patches; most of the lawn stays plain.
    expect(blooms[0]).toBeGreaterThan((98 * 84) / 2);
    expect(blooms[1] + blooms[2]).toBeGreaterThan(300);
  });
});
