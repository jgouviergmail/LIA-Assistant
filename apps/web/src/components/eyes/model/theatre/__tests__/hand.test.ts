/** The person's hand: stroked, poked, carried, shaken, put down. */
import { describe, expect, it } from 'vitest';
import { bodyOf, BIP, EVERY_BODY, nameOf } from '../../__tests__/published';
import { restChannelValues } from '../../../rig/channels';
import { createDrawList } from '../../scene/draws';
import type { Gesture } from '../hand';
import { createTheatre } from '../index';

const FRAME = 1 / 60;

function held(wearer = BIP) {
  const told: Gesture[] = [];
  const list = createDrawList();
  const theatre = createTheatre(bodyOf(wearer), list, what => told.push(what));
  const { hand, actor } = theatre;
  let now = 0;
  const run = (seconds: number, each: (t: number) => void = () => {}) => {
    for (let t = 0; t < seconds; t += FRAME) {
      each(t);
      now += FRAME;
      list.clear();
      theatre.step({
        values: restChannelValues(),
        travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 },
        dt: FRAME,
      });
      theatre.furnish();
    }
  };
  const face = actor.anatomy.marks.eyes;
  const poke = (x = 0.2, high = face) => {
    hand.press({ x, high });
    hand.release();
  };
  const parts = () => new Set(list.draws.slice(0, list.count).map(draw => draw.part));
  run(0.1);
  return { theatre, hand, told, run, poke, parts, face, clock: () => now };
}

describe('a hand on the companion', () => {
  it('that strokes its head slowly makes it purr, hearts and all', () => {
    const { hand, told, run, parts, face, theatre, clock } = held();
    run(2.2, t => hand.hover({ x: Math.sin(t * 5) * 0.45, high: face + 0.25 }, clock()));
    expect(told).toEqual(['stroke']);
    expect(theatre.face).toBe('tender');
    expect(parts()).toContain('heart');
    hand.hover(null, clock());
    run(3);
    expect(theatre.face).toBeNull();
    expect(parts()).not.toContain('heart');
  });

  it('that only passes, fast or beside it, is no caress', () => {
    const { hand, told, run, face, clock } = held();
    run(1, t => hand.hover({ x: Math.sin(t * 60) * 0.9, high: face }, clock()));
    run(1.5, t => hand.hover({ x: 3 + Math.sin(t * 5) * 0.4, high: face }, clock()));
    expect(told).toEqual([]);
  });

  it('that pokes it is funny three times, too much the fourth, and one too many the fifth', () => {
    const { told, run, poke, theatre } = held();
    const faces: (string | null)[] = [];
    for (let i = 0; i < 5; i += 1) {
      poke();
      run(0.6);
      faces.push(theatre.face);
    }
    expect(told).toEqual(['poke', 'poke', 'poke', 'enough', 'sulk']);
    expect(faces.slice(0, 4)).toEqual(['joy', 'joy', 'joy', 'anger']);
  });

  it('that comes back later finds it in a good mood again', () => {
    const { told, run, poke } = held();
    for (let i = 0; i < 3; i += 1) {
      poke();
      run(0.6);
    }
    run(7);
    poke();
    expect(told).toEqual(['poke', 'poke', 'poke', 'poke']);
  });

  it('that misses it does nothing', () => {
    const { told, hand } = held();
    expect(hand.press({ x: 2.6, high: 1 })).toBe(false);
    hand.release();
    expect(told).toEqual([]);
  });

  it.each(EVERY_BODY.map(one => [nameOf(one), one] as const))(
    'finds %s where it is seen, and nothing beside it',
    (_name, wearer) => {
      const { hand, theatre } = held(wearer);
      const { marks, half } = theatre.actor.anatomy;
      expect(hand.touches({ x: 0, high: marks.eyes })).toBe(true);
      expect(hand.touches({ x: 0, high: marks.top * 0.5 })).toBe(true);
      expect(hand.touches({ x: half + 0.9, high: marks.eyes })).toBe(false);
      expect(hand.touches({ x: 0, high: marks.top + 1 })).toBe(false);
    }
  );
});

describe('carried', () => {
  it('it hangs, swings with the hand, and lands on its feet', () => {
    const { hand, told, run, theatre } = held();
    hand.carry({ x: 0, high: 2 });
    run(0.4, () => hand.carry({ x: 4, high: 0 }));
    expect(told).toEqual(['lift']);
    expect(hand.heldBy).toBeGreaterThan(1);
    expect(hand.numbers.y).toBeGreaterThan(0.2);
    expect(Math.abs(hand.numbers.lean ?? 0)).toBeGreaterThan(3);
    expect(theatre.quick).toBe(true);
    hand.drop();
    run(1.2);
    expect(told).toEqual(['lift', 'land']);
    expect(hand.heldBy).toBeNull();
    run(4);
    expect(hand.numbers.y).toBeCloseTo(0, 2);
    expect(theatre.quick).toBe(false);
  });

  it('it likes the ride, is afraid of being shaken, and sees stars', () => {
    const { hand, told, run, theatre, parts } = held();
    hand.carry({ x: 0, high: 0 });
    run(2, () => hand.carry({ x: 0.5, high: 0 }));
    expect(theatre.face).toBe('joy');
    run(1.6, t => hand.carry({ x: Math.cos(t * 13) * 11, high: 0 }));
    expect(told).toContain('shake');
    expect(theatre.face).toBe('fear');
    hand.drop();
    run(1);
    expect(theatre.face).toBe('worried');
    expect(parts()).toContain('star');
    run(5);
    expect(theatre.face).toBeNull();
  });

  it('a hand that stops moving no longer pushes it', () => {
    const { hand, run } = held();
    hand.carry({ x: 9, high: 0 });
    run(0.3, () => hand.carry({ x: 9, high: 0 }));
    run(6);
    expect(Math.abs(hand.numbers.lean ?? 0)).toBeLessThan(1);
    hand.drop();
  });
});
