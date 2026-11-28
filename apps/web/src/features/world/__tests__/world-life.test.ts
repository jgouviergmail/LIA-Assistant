import { expect, it } from 'vitest';
import { WORLD } from '../definition';
import { compileNavigation, isWalkable } from '../navigation';
import { ambientLifeAt, catAt, lifeBudget } from '../world-life';
import { readWorldEnvironment, atmosphereAt } from '../atmosphere';
it('keeps the decorative black cat inside its room and out of solid furniture over many cycles', () => {
  const nav = compileNavigation(WORLD),
    room = WORLD.zones.find(z => z.id === 'divination')!;
  for (let time = 0; time < 300; time += 0.1) {
    const cat = catAt(WORLD, time)!;
    expect(cat.x).toBeGreaterThan(room.x);
    expect(cat.x + cat.width).toBeLessThan(room.x + room.width);
    expect(cat.y).toBeGreaterThan(room.y);
    expect(cat.y + cat.depth).toBeLessThan(room.y + room.height);
    expect(isWalkable(nav, { x: cat.x + cat.width / 2, y: cat.y + cat.depth / 2 })).toBe(true);
    expect(cat.blocking).toBe(false);
  }
});
it('only shows butterflies with fresh clear weather in daytime, bounds the budget and respects reduced motion', () => {
  const time = Date.parse('2026-10-25T12:00:00Z');
  const anchor = readWorldEnvironment(
    {
      server_time: time / 1000,
      timezone: 'UTC',
      weather: {
        temperature_c: 18,
        condition_code: 'Clear',
        wind_speed_kmh: 2,
        observed_at: new Date(time - 1000).toISOString(),
        expires_at: new Date(time + 1000).toISOString(),
      },
    },
    0
  )!;
  const sunny = atmosphereAt(anchor, 0);
  expect(lifeBudget(sunny, 'high', false)).toEqual({ birds: 5, butterflies: 4 });
  expect(lifeBudget(sunny, 'low', false)).toEqual({ birds: 1, butterflies: 1 });
  expect(lifeBudget(sunny, 'high', true)).toEqual({ birds: 0, butterflies: 0 });
  expect(lifeBudget({ ...sunny, phase: 'night' }, 'high', false)).toEqual({
    birds: 0,
    butterflies: 0,
  });
  expect(lifeBudget(atmosphereAt(anchor, 1001), 'high', false).butterflies).toBe(0);
  expect(lifeBudget({ ...sunny, sunny: false }, 'high', false).butterflies).toBe(0);
});

it('gives garden visitors long stationary rests between bounded journeys', () => {
  const atmosphere = { phase: 'noon', sunny: true } as Parameters<typeof lifeBudget>[0];
  const frames = Array.from({ length: 121 }, (_, t) =>
    ambientLifeAt(WORLD, atmosphere, t, 'high', false)
  );
  // One bird and one butterfly: five perches precede the four flower journeys.
  for (const index of [0, 5]) {
    const phases = new Set(frames.map(frame => frame[index].pose));
    expect(phases.has('rest')).toBe(true);
    expect(phases.has('travel')).toBe(true);
    expect(
      frames.every(
        frame => Number.isFinite(frame[index].point.x) && Number.isFinite(frame[index].point.y)
      )
    ).toBe(true);
    expect(
      frames.some(
        (frame, t) =>
          t > 0 &&
          frame[index].pose === 'rest' &&
          frame[index].point.x === frames[t - 1][index].point.x &&
          frame[index].point.y === frames[t - 1][index].point.y
      )
    ).toBe(true);
  }
});
it('lets the cat rest for several seconds before it strolls', () => {
  const start = catAt(WORLD, 0)!;
  expect(catAt(WORLD, 5)).toEqual(start);
  expect(catAt(WORLD, 15)).not.toEqual(start);
});

it('lands every visitor at authored garden furniture or flower patches and eases both landings', () => {
  const a = { phase: 'noon', sunny: true } as Parameters<typeof lifeBudget>[0];
  const garden = WORLD.zones.find(z => z.id === 'garden')!;
  const BIRDS = 5;
  expect(ambientLifeAt(WORLD, a, 0, 'high', false)).toHaveLength(BIRDS + 4);
  for (let index = 0; index < BIRDS + 4; index++) {
    const samples = Array.from(
      { length: 65 },
      (_, t) =>
        ambientLifeAt(WORLD, a, t - (index < BIRDS ? index : index - BIRDS) * 11, 'high', false)[
          index
        ]
    );
    for (const frame of samples.filter(frame => frame.pose === 'rest')) {
      expect(frame.point.x).toBeGreaterThanOrEqual(garden.x);
      expect(frame.point.y).toBeGreaterThanOrEqual(garden.y);
      expect(frame.point.x).toBeLessThan(garden.x + garden.width);
      expect(frame.point.y).toBeLessThan(garden.y + garden.height);
      // Three benches, then the scarecrow that frightens nobody and the birdbath.
      const kinds =
        index < 3
          ? ['bench']
          : index === 3
            ? ['scarecrow']
            : index === 4
              ? ['birdbath']
              : ['flowers'];
      const surface = WORLD.props.find(
        prop =>
          kinds.includes(prop.kind) &&
          frame.point.x >= prop.x - 0.3 &&
          frame.point.x <= prop.x + prop.width + 0.3 &&
          frame.point.y >= prop.y &&
          frame.point.y <= prop.y + prop.depth
      );
      expect(surface, 'visitor ' + index).toBeDefined();
      if (index < 3) expect(frame.elevation).toBeCloseTo(0.62);
    }
    if (index >= BIRDS)
      expect(
        new Set(samples.filter(f => f.pose === 'rest').map(f => `${f.point.x},${f.point.y}`)).size
      ).toBeGreaterThan(1);
    for (const boundary of [18, 26, 44, 52, 64]) {
      const near = (t: number) =>
        ambientLifeAt(WORLD, a, t - (index < BIRDS ? index : index - BIRDS) * 11, 'high', false)[
          index
        ];
      const before = near(boundary - 0.001),
        after = near(boundary + 0.001);
      expect(
        Math.hypot(before.point.x - after.point.x, before.point.y - after.point.y)
      ).toBeLessThan(0.0001);
      expect(Math.abs(before.elevation - after.elevation)).toBeLessThan(0.0001);
    }
  }
});
it('shows a separate stretch between the cat rest and walk', () => {
  expect(catAt(WORLD, 8)!.height).not.toBe(catAt(WORLD, 0)!.height);
  expect(catAt(WORLD, 8)!.height).not.toBe(catAt(WORLD, 15)!.height);
});

it('gives the cat a visibly extended foreleg during its stretch', async () => {
  const { roomModel } = await import('../art/room-models');
  const rest = roomModel(catAt(WORLD, 0)!)!;
  const stretch = roomModel(catAt(WORLD, 8)!)!;
  const longLeg = (parts: typeof rest) =>
    parts.some(
      part =>
        part.kind === 'box' && part.color === '#1d2731' && Math.max(part.width, part.depth) >= 0.25
    );
  expect(longLeg(rest)).toBe(false);
  expect(longLeg(stretch)).toBe(true);
});

it('blends visitor wings and cat poses continuously around phase boundaries', async () => {
  const { ambientWingAmount, catPoseBlendAt } = await import('../world-life');
  for (const boundary of [18, 26, 44, 52, 64]) {
    expect(
      Math.abs(ambientWingAmount(boundary - 0.001, 0) - ambientWingAmount(boundary + 0.001, 0))
    ).toBeLessThan(0.001);
  }
  for (const boundary of [7, 10, 20, 28]) {
    const before = catPoseBlendAt(boundary - 0.001),
      after = catPoseBlendAt(boundary + 0.001);
    for (const pose of ['rest', 'stretch', 'walk'] as const) {
      expect(Math.abs(before[pose] - after[pose])).toBeLessThan(0.01);
      expect(before[pose]).toBeGreaterThanOrEqual(0);
      expect(after[pose]).toBeLessThanOrEqual(1);
    }
    expect(Object.values(after).reduce((a, b) => a + b, 0)).toBeCloseTo(1);
  }
});

it('uses at most two finite cat sprites while retaining a shared center through pose and turn blends', async () => {
  const { catRenderLayers } = await import('../world-life');
  for (let time = 0; time < 112; time += 0.25) {
    const cat = catAt(WORLD, time)!;
    const layers = catRenderLayers(cat, time);
    expect(layers.length).toBeLessThanOrEqual(2);
    expect(layers.reduce((sum, layer) => sum + layer.alpha, 0)).toBeCloseTo(1);
    for (const layer of layers) {
      expect([0.45, 0.6, 0.75]).toContain(layer.prop.height);
      expect(layer.prop.x + layer.prop.width / 2).toBeCloseTo(cat.x + cat.width / 2);
      expect(layer.prop.y + layer.prop.depth / 2).toBeCloseTo(cat.y + cat.depth / 2);
    }
  }
});

it('keeps cached cat sprite weights continuous through each pose and direction transition', async () => {
  const { catRenderLayers } = await import('../world-life');
  const keys = new Set<string>();
  const weights = (time: number) => {
    const layers = catRenderLayers(catAt(WORLD, time)!, time);
    return new Map(
      layers.map(({ prop, alpha }) => {
        const key = `${prop.facing}:${prop.height}`;
        keys.add(key);
        return [key, alpha];
      })
    );
  };
  for (let t = 0; t < 112; t += 0.25) weights(t);
  expect(keys.size).toBeLessThanOrEqual(12);
  for (const t of [6, 8, 9, 11, 19, 21, 24, 28, 56, 84, 112]) {
    const left = weights(t - 0.0001),
      right = weights(t + 0.0001);
    for (const key of new Set([...left.keys(), ...right.keys()]))
      expect(Math.abs((left.get(key) ?? 0) - (right.get(key) ?? 0))).toBeLessThan(0.001);
  }
});

it('honors an interaction turn throughout the cat blend without moving its center', async () => {
  const { catRenderLayers } = await import('../world-life');
  for (const time of [3, 7, 10, 20, 25, 27]) {
    const cat = catAt(WORLD, time)!;
    const turned = {
      ...cat,
      facing: ((cat.facing! + 1) % 4) as 0 | 1 | 2 | 3,
      width: cat.depth,
      depth: cat.width,
      x: cat.x + (cat.width - cat.depth) / 2,
      y: cat.y + (cat.depth - cat.width) / 2,
    };
    const original = catRenderLayers(cat, time),
      changed = catRenderLayers(turned, time);
    expect(changed.map(layer => layer.prop.facing)).toEqual(
      original.map(layer => (layer.prop.facing! + 1) % 4)
    );
    expect(changed.map(layer => layer.alpha)).toEqual(original.map(layer => layer.alpha));
  }
});

it('interpolates one articulated cat mesh with continuous head and limb positions', async () => {
  const { catModelAt } = await import('../art/cat-blend');
  const { catRenderLayers } = await import('../world-life');
  const mesh = (time: number) => catModelAt(catRenderLayers(catAt(WORLD, time)!, time));
  for (const boundary of [6, 8, 9, 11, 19, 21, 24, 28]) {
    const before = mesh(boundary - 0.001),
      after = mesh(boundary + 0.001);
    expect(before).toHaveLength(after.length);
    expect(before.filter(p => p.kind === 'box' && p.color === '#1b2632')).toHaveLength(1);
    expect(before.filter(p => p.kind === 'face' && p.color === '#e3d377')).toHaveLength(2);
    for (let i = 0; i < before.length; i++) {
      const left = before[i],
        right = after[i];
      expect(left.kind).toBe(right.kind);
      if (left.kind === 'box' && right.kind === 'box') {
        expect(
          Math.abs(left.x - right.x) + Math.abs(left.y - right.y) + Math.abs(left.z - right.z)
        ).toBeLessThan(0.01);
      }
    }
  }
});
