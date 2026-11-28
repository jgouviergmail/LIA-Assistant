import { expect, it } from 'vitest';
import { pondFishAt } from '../art/pond';

it('pauses at each end and turns without a position jump', () => {
  expect(pondFishAt(0, 0).progress).toBe(pondFishAt(8, 0).progress);
  expect(pondFishAt(25, 0).progress).toBe(pondFishAt(34, 0).progress);
  expect(pondFishAt(18, 0).progress).toBeGreaterThan(0);
  expect(pondFishAt(18, 0).progress).toBeLessThan(1);
  for (const boundary of [0, 12, 24, 36, 48]) {
    expect(
      Math.abs(pondFishAt(boundary - 0.001, 0).progress - pondFishAt(boundary + 0.001, 0).progress)
    ).toBeLessThan(0.001);
    expect(
      Math.abs(pondFishAt(boundary - 0.001, 0).angle - pondFishAt(boundary + 0.001, 0).angle)
    ).toBeLessThan(0.001);
  }
});

it('rests under real water lilies and keeps rings quiet between appearances', async () => {
  const { pondRippleAt } = await import('../art/pond-motion');
  const { WORLD } = await import('../definition');
  const pond = WORLD.props.find(p => p.kind === 'pond')!;
  const lilies = WORLD.props.filter(p => p.kind === 'waterlily');
  for (const t of [0, 30]) {
    const fish = pondFishAt(t, 0);
    expect(
      lilies.some(
        l =>
          pond.x + fish.x >= l.x &&
          pond.x + fish.x <= l.x + l.width &&
          pond.y + fish.y >= l.y &&
          pond.y + fish.y <= l.y + l.depth
      )
    ).toBe(true);
  }
  expect(pondRippleAt(1, 0)).not.toBeNull();
  expect(pondRippleAt(10, 0)).toBeNull();
  expect(pondRippleAt(20, 0)).toBeNull();
});
