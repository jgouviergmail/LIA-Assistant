/**
 * What surrounds a 3D companion: which weather brings what, whether the canvas holds it, and
 * what stays in the room when the body hops.
 */
import { describe, expect, it } from 'vitest';
import type { BodyMotionPose } from '../../body-motion-geometry';
import type { EyeAccessory } from '../../expression-engine';
import { ambientMotion } from '../../rig/ambient';
import { restChannelValues, type ChannelKey, type ChannelValues } from '../../rig/channels';
import { poseBip } from '../bip-pose';
import { EM_PER_UNIT, GROUND_EM, type Framing } from '../framing';
import { carried } from '../matrix';
import { composeScene, type SceneNeeds } from '../scene';
import { createDrawList, type PropDraw, type PropName } from '../scene/draws';
import type { AccessoryMoment, MarkMoment } from '../scene/signs';
import { STILL_STAGE } from '../scene/stage';
import { fanning } from '../scene/worn';
import { createSkeleton } from '../skeleton';
import { publishedBody, publishedProps, trianglesOf, verticesOf } from './published';

const skeleton = createSkeleton(publishedBody().header);
const props = publishedProps();
const vertices = verticesOf(props),
  triangles = trianglesOf(props);
/** The corners of one prop, as they were modelled. */
const cornersOf = (part: string) => {
  const [first, count] = props.header.parts[part];
  return [...new Set(triangles.slice(first, first + count))].map(i => vertices[i].at);
};
const corners = new Map(Object.keys(props.header.parts).map(part => [part, cornersOf(part)]));

interface Frame {
  values?: Partial<ChannelValues>;
  moving?: boolean;
  stage?: BodyMotionPose;
  mark?: MarkMoment | null;
  accessory?: AccessoryMoment | null;
}

/** One frame of a weather, `now` milliseconds into its life. */
function frame(
  { values: partial, moving = true, stage = STILL_STAGE, mark = null, accessory = null }: Frame,
  now = 0
): { needs: SceneNeeds; draws: readonly PropDraw[] } {
  const values: ChannelValues = { ...restChannelValues(), ...partial };
  Object.assign(values, ambientMotion(values, now, !moving));
  poseBip(skeleton, values, fanning(values));
  skeleton.solve();
  const list = createDrawList();
  const needs = composeScene(list, {
    values,
    moving,
    stage,
    mark,
    accessory,
    head: skeleton.carrier('head'),
    body: skeleton.carrier('body'),
    hand: skeleton.carrier('hand.R'),
  });
  return { needs, draws: list.draws.slice(0, list.count) };
}

/** Where a point of the scene is seen, in em from the centre of the frame. */
function seen(draw: PropDraw, [x, y, z]: readonly number[]): [number, number] {
  const at = [0, 1, 2].map(row => carried(draw.place, row, x, y, z));
  const depth = (10 + at[1]) / 10;
  const height = 1.31 + (at[2] - 1.31) / depth;
  return [(at[0] / depth) * EM_PER_UNIT, GROUND_EM - height * EM_PER_UNIT];
}

/** How far the draws of a frame leave the canvas asked for them, in em. */
function overflow(draws: readonly PropDraw[], framing: Framing): { part: string; by: number } {
  let worst = { part: 'nothing', by: -Infinity };
  for (const draw of draws) {
    if (draw.tint[3] < 0.02) continue;
    // A soft card is empty long before its corners.
    const share = draw.part === 'card' ? 0.8 : 1;
    for (const corner of corners.get(draw.part) ?? []) {
      const [x, y] = seen(
        draw,
        corner.map(v => v * share)
      );
      const by = Math.max(framing.left - x, x - framing.right, framing.top - y, y - framing.bottom);
      if (by > worst.by) worst = { part: draw.part, by };
    }
  }
  return worst;
}

const names = (draws: readonly PropDraw[]) => new Set(draws.map(draw => draw.part));
const MOMENTS = Array.from({ length: 32 }, (_, i) => i * 317);

const WEATHERS: Record<string, { values: Partial<ChannelValues>; brings: PropName[] }> = {
  rain: {
    values: { weatherRain: 0.7 },
    brings: ['umbrella-canopy', 'umbrella-mast', 'umbrella-socket', 'cloud', 'drop'],
  },
  storm: { values: { weatherStorm: 1 }, brings: ['cloud', 'bolt', 'drop'] },
  snow: { values: { weatherSnow: 1 }, brings: ['cloud', 'flake'] },
  wind: { values: { weatherWind: 1 }, brings: ['gust-loop', 'gust-wave', 'leaf'] },
  fog: { values: { weatherFog: 1 }, brings: ['card'] },
  cold: {
    values: { weatherCold: 0.65 },
    brings: ['scarf', 'scarf-knot', 'scarf-tail-long', 'scarf-tail-short'],
  },
  freezing: { values: { weatherFreezing: 1 }, brings: ['crown', 'card'] },
  hot: { values: { weatherHot: 0.85 }, brings: ['fan'] },
  heat: { values: { weatherHeat: 1 }, brings: ['drop'] },
  sun: { values: { weatherSun: 1 }, brings: ['sun-core', 'sun-rays', 'card'] },
  'veiled sun': { values: { weatherSun: 1, weatherCloud: 1 }, brings: ['sun-core', 'cloud'] },
  'a first drop': { values: { weatherDrop: 0.6 }, brings: ['drop'] },
  'a first flake': { values: { weatherFlake: 0.6 }, brings: ['flake'] },
};

describe('each weather brings its own things', () => {
  it.each(Object.entries(WEATHERS))('%s', (_name, { values, brings }) => {
    const met = new Set(MOMENTS.flatMap(now => [...names(frame({ values }, now).draws)]));
    for (const part of brings) expect(met).toContain(part);
  });

  it('brings nothing without a weather, nor for the moon: the page keeps it behind', () => {
    expect(frame({}).draws).toHaveLength(0);
    expect(frame({ values: { weatherNight: 0.7 } }).draws).toHaveLength(0);
    expect(frame({ values: { weatherRain: 0.01 } }).draws).toHaveLength(0);
    expect(frame({}).needs.quick).toBe(false);
  });

  it('composes the weathers that come together', () => {
    const { draws } = frame({ values: { weatherRain: 0.7, weatherFreezing: 1, weatherWind: 1 } });
    for (const part of ['umbrella-canopy', 'crown', 'leaf']) expect(names(draws)).toContain(part);
  });

  it('keeps still for who asks for less motion: what is worn stays, nothing falls', () => {
    for (const { values } of Object.values(WEATHERS)) {
      const { draws, needs } = frame({ values, moving: false });
      expect(needs.quick).toBe(false);
      if (values.weatherDrop || values.weatherFlake || values.weatherHeat) continue;
      for (const part of ['drop', 'splash', 'flake'] as const)
        expect(names(draws)).not.toContain(part);
    }
    const rainy = names(frame({ values: { weatherRain: 0.7 }, moving: false }).draws);
    expect(rainy).toEqual(
      new Set(['umbrella-socket', 'umbrella-mast', 'umbrella-canopy', 'cloud'])
    );
  });
});

describe('the canvas asked for holds what is drawn', () => {
  const leans: Partial<ChannelValues>[] = [
    {},
    { headYaw: 1, headPitch: -1, tilt: 10, mass: 1.06 },
    { headYaw: -1, headPitch: 1, tilt: -10, armL: 14, wristL: 12 },
  ];
  it.each(Object.entries(WEATHERS))('%s, whatever the moment and the pose', (_name, { values }) => {
    for (const lean of leans)
      for (const weight of [0.3, 0.7, 1])
        for (const now of MOMENTS) {
          const arriving: Partial<ChannelValues> = { ...lean };
          for (const [key, value] of Object.entries(values) as [ChannelKey, number][])
            arriving[key] = value * weight;
          const { draws, needs } = frame({ values: arriving }, now);
          const worst = overflow(draws, needs.framing);
          expect(worst.by, `${worst.part} at ${now} ms, weight ${weight}`).toBeLessThanOrEqual(
            0.02
          );
        }
  });

  it('marks and accessories, alone and under an umbrella', () => {
    const skies: Partial<ChannelValues>[] = [{}, { weatherRain: 0.7 }, { weatherFreezing: 1 }];
    for (const values of skies.flatMap(sky => leans.map(lean => ({ ...sky, ...lean }))))
      for (let step = 0; step <= 24; step += 1) {
        for (const glyph of ['?', '!', 'z', '…']) {
          const mark = { glyph, age: step * 170, leaving: null };
          const { draws, needs } = frame({ values, mark }, step * 170);
          const worst = overflow(draws, needs.framing);
          expect(worst.by, `${glyph} ${worst.part}`).toBeLessThanOrEqual(0.02);
        }
        for (const kind of ['tear', 'sweat', 'sparkle'] satisfies EyeAccessory[]) {
          const { draws, needs } = frame({ values, accessory: { kind, share: step / 24 } });
          const worst = overflow(draws, needs.framing);
          expect(worst.by, `${kind} ${worst.part}`).toBeLessThanOrEqual(0.02);
        }
      }
  });

  it('a hop and a lean, with the weather left in the room', () => {
    for (const stage of [
      { x: 0.4, y: -0.45, roll: 9, sx: 1.06, sy: 0.94 },
      { x: -3, y: 0.1, roll: -12, sx: 0.95, sy: 1.05 },
    ])
      for (const { values } of Object.values(WEATHERS))
        for (const now of MOMENTS.slice(0, 12)) {
          const { draws, needs } = frame({ values, stage }, now);
          const worst = overflow(draws, needs.framing);
          expect(worst.by, `${worst.part} at ${now} ms`).toBeLessThanOrEqual(0.02);
        }
  });
});

describe('the sky stays in the room', () => {
  /** What the page does to a point of the canvas (`.lia-body-motion`). */
  const onPage = ([x, y]: [number, number], s: BodyMotionPose): [number, number] => {
    const a = (s.roll * Math.PI) / 180;
    const [w, h] = [x * s.sx, y * s.sy];
    return [s.x + w * Math.cos(a) - h * Math.sin(a), s.y + w * Math.sin(a) + h * Math.cos(a)];
  };
  const cloudAt = (stage: BodyMotionPose) => {
    const { draws } = frame({ values: { weatherSnow: 1 }, stage, moving: false });
    return onPage(
      seen(
        draws.find(draw => draw.part === 'cloud')!,
        [0, 0, 0]
      ),
      stage
    );
  };

  it('a hop, a lean and a squash leave a cloud where it was', () => {
    const still = cloudAt(STILL_STAGE);
    for (const stage of [
      { x: 0.12, y: -0.3, roll: 0, sx: 1, sy: 1 },
      { x: 0, y: 0, roll: 8, sx: 1, sy: 1 },
      { x: 0, y: 0, roll: 0, sx: 1.08, sy: 0.9 },
      { x: -0.15, y: -0.2, roll: -6, sx: 0.96, sy: 1.04 },
    ]) {
      const now = cloudAt(stage);
      expect(now[0]).toBeCloseTo(still[0], 1);
      expect(now[1]).toBeCloseTo(still[1], 1);
    }
  });

  it('a walk across the window takes the weather along', () => {
    const still = cloudAt(STILL_STAGE);
    const far = cloudAt({ x: 6, y: 0, roll: 0, sx: 1, sy: 1 });
    expect(far[0] - still[0]).toBeGreaterThan(5);
  });
});

describe('lightning is gentle on the eyes', () => {
  it('never flashes more than three times in any one second', () => {
    const light = (now: number) => {
      const { draws } = frame({ values: { weatherStorm: 1 } }, now);
      return Math.max(...draws.filter(d => d.part === 'bolt').map(d => d.beat[0]));
    };
    const flashes: number[] = [];
    let previous = light(0);
    for (let now = 10; now < 9600 * 2; now += 10) {
      const next = light(now);
      if (previous < 0.8 && next >= 0.8) flashes.push(now);
      previous = next;
    }
    expect(flashes.length).toBeGreaterThan(3);
    for (const start of flashes)
      expect(flashes.filter(t => t >= start && t < start + 1000).length).toBeLessThanOrEqual(3);
  });
});

describe('a mark finds its place', () => {
  const markOf = (values: Partial<ChannelValues>) => {
    const { draws } = frame({ values, mark: { glyph: '?', age: 900, leaving: null } });
    return seen(
      draws.find(draw => draw.part === 'mark-question')!,
      [0, 0, 0]
    );
  };
  it('above the head, over the frost, beside the umbrella', () => {
    const [x, y] = markOf({});
    expect(Math.abs(x)).toBeLessThan(0.1);
    expect(markOf({ weatherFreezing: 1 })[1]).toBeLessThan(y - 0.15);
    expect(markOf({ weatherRain: 0.7 })[0]).toBeGreaterThan(1.2);
  });

  it('grows as it arrives, is gone once it has left, and ignores a glyph it does not know', () => {
    const size = (mark: MarkMoment) =>
      frame({ mark }).draws.reduce((sum, draw) => sum + Math.abs(draw.place[0]), 0);
    expect(size({ glyph: '!', age: 0, leaving: null })).toBe(0);
    expect(size({ glyph: '!', age: 120, leaving: null })).toBeLessThan(
      size({ glyph: '!', age: 900, leaving: null })
    );
    expect(size({ glyph: '!', age: 900, leaving: 260 })).toBe(0);
    expect(frame({ mark: { glyph: '♪', age: 900, leaving: null } }).draws).toHaveLength(0);
  });
});
