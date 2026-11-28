import { expect, it } from 'vitest';
import { LIA_SINK, LIA_TALL, liaHeadroom, liaStance } from '../art/lia-stance';
import { WORLD } from '../definition';
import { compilePoseSlots } from '../pose-slots';

const slots = compilePoseSlots(WORLD);
const slot = (id: string) => {
  const found = slots.find(item => item.id === id);
  if (!found) throw new Error('Missing ' + id);
  return found;
};

it('stands exactly as before when nothing holds the companion', () => {
  for (const facing of [0, 1, 2, 3])
    // Standing, the picture is set down so that the soles, not the toes, are on the floor point.
    expect(liaStance(null, facing)).toEqual({
      view: facing,
      x: 0,
      y: LIA_SINK,
      turn: 0,
      lying: false,
    });
  expect(LIA_SINK).toBeGreaterThan(0);
  expect(liaHeadroom(null)).toBe(LIA_TALL - LIA_SINK);
  expect(liaHeadroom(undefined)).toBe(LIA_TALL - LIA_SINK);
});

it('sits with its hips on the seat and its legs hanging in front', () => {
  const bench = slot('pond-bench:1'),
    chair = slot('terrace-chair-a-n:0');
  for (const seat of [bench, chair]) {
    const stance = liaStance(seat, 2);
    // The seat decides the view, whichever way LIA walked up.
    expect(stance.view).toBe(seat.facing);
    expect(stance.lying).toBe(false);
    expect(stance.turn).toBe(0);
    // Raised by the seat's height, less the legs that hang below it.
    const drop = stance.y + seat.elevation * 32;
    expect(drop).toBeGreaterThan(8);
    expect(drop).toBeLessThan(18);
    expect(liaHeadroom(seat)).toBeGreaterThan(liaHeadroom(null));
    expect(liaHeadroom(seat)).toBeLessThan(liaHeadroom(null) + seat.elevation * 32);
  }
  // A seat that faces the viewer is taken at its near edge; one that faces away, at its middle.
  const front = slots.find(item => item.kind === 'sit' && item.facing === 1)!,
    back = slots.find(item => item.kind === 'sit' && item.facing === 3)!;
  expect(liaStance(front, 0).x).not.toBe(0);
  expect(liaStance(back, 0).x).toBe(0);
});

it('lies along what it lies on, head to the far end, in a view that shows its face', () => {
  const lounger = slot('sun-lounger-a:0');
  const stance = liaStance(lounger, 3);
  expect(stance.lying).toBe(true);
  expect([0, 1]).toContain(stance.view);
  // Turned onto the isometric axis: neither upright nor flat.
  expect(Math.abs(stance.turn)).toBeCloseTo(Math.atan(2));
  const ground = { ...lounger, id: 'lia:stars', prop: '', elevation: 0.04, facing: 1 as const };
  expect(liaStance(ground, 0).turn).toBe(stance.turn);
  // On the ground LIA lies lower than on a day bed, and lower than it stands.
  expect(liaHeadroom(ground)).toBeLessThan(liaHeadroom(lounger));
  expect(liaHeadroom(ground)).toBeLessThan(liaHeadroom(null));
  const across = liaStance({ ...lounger, facing: 0 }, 1);
  expect(across.turn).toBe(-stance.turn);
  expect(across.view).not.toBe(stance.view);
});
