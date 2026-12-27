/**
 * What surrounds a 3D companion: which weather brings what, whether the canvas holds it on every
 * body, and where a mark finds its place.
 */
import { describe, expect, it } from 'vitest';
import type { EyeAccessory } from '../../expression-engine';
import { ambientMotion } from '../../rig/ambient';
import { restChannelValues, type ChannelKey, type ChannelValues } from '../../rig/channels';
import { castOf, type Wearer } from '../cast';
import { createComposer } from '../composer';
import { EM_PER_UNIT, GROUND_EM, type Framing } from '../framing';
import type { PropsHeader, Geometry } from '../geometry-file';
import { carried } from '../matrix';
import type { PropDraw, PropName } from '../scene/draws';
import type { AccessoryMoment, MarkMoment } from '../scene/signs';
import {
  BIP,
  EVERY_BODY,
  nameOf,
  publishedBody,
  publishedGarments,
  publishedProps,
  trianglesOf,
  verticesOf,
} from './published';

type Corners = ReadonlyMap<string, readonly (readonly [number, number, number])[]>;
/** The corners of each thing of a file, as they were modelled. */
function cornersOf(props: Geometry<PropsHeader>): Corners {
  const vertices = verticesOf(props),
    triangles = trianglesOf(props);
  return new Map(
    Object.entries(props.header.parts).map(([part, [first, count]]) => [
      part,
      [...new Set(triangles.slice(first, first + count))].map(i => vertices[i].at),
    ])
  );
}
const SHARED = new Map([
  ...cornersOf(publishedProps('weather')),
  ...cornersOf(publishedProps('theatre')),
]);

interface Frame {
  values?: Partial<ChannelValues>;
  moving?: boolean;
  mark?: MarkMoment | null;
  accessory?: AccessoryMoment | null;
}

/** One companion, dressed: its weather a frame at a time. */
function dressed(wearer: Wearer = BIP) {
  const garments = publishedGarments(wearer);
  const { knot, ends, band } = garments.header.places;
  const corners = new Map([...SHARED, ...cornersOf(garments)]);
  const composer = createComposer(publishedBody(wearer), castOf(wearer));
  composer.wear({ knot, ends, band });
  return {
    corners,
    /** One frame of a weather, `now` milliseconds into its life. */
    frame(
      { values: partial, moving = true, mark = null, accessory = null }: Frame,
      now = 0
    ): { framing: Framing; quick: boolean; draws: readonly PropDraw[] } {
      const values: ChannelValues = { ...restChannelValues(), ...partial };
      Object.assign(values, ambientMotion(values, now, !moving));
      const { framing, quick } = composer.compose(
        { values, travel: { x: 0, y: 0, roll: 0, sx: 1, sy: 1 }, mark, accessory, elapsed: 400 },
        moving
      );
      const { props } = composer.picture(100, 100, framing);
      return { framing, quick, draws: props.draws.slice(0, props.count) };
    },
  };
}
const bip = dressed();

/** Where a point of the scene is seen, in em from the centre of the frame. */
function seen(draw: PropDraw, [x, y, z]: readonly number[]): [number, number] {
  const at = [0, 1, 2].map(row => carried(draw.place, row, x, y, z));
  const depth = (10 + at[1]) / 10;
  const height = 1.31 + (at[2] - 1.31) / depth;
  return [(at[0] / depth) * EM_PER_UNIT, GROUND_EM - height * EM_PER_UNIT];
}

/** How far the draws of a frame leave the canvas asked for them, in em. */
function overflow(
  draws: readonly PropDraw[],
  framing: Framing,
  corners: Corners
): { part: string; by: number } {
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
    const met = new Set(MOMENTS.flatMap(now => [...names(bip.frame({ values }, now).draws)]));
    for (const part of brings) expect(met).toContain(part);
  });

  it('brings nothing without a weather, nor for the moon: the page keeps it behind', () => {
    expect(bip.frame({}).draws).toHaveLength(0);
    expect(bip.frame({ values: { weatherNight: 0.7 } }).draws).toHaveLength(0);
    expect(bip.frame({ values: { weatherRain: 0.01 } }).draws).toHaveLength(0);
    expect(bip.frame({}).quick).toBe(false);
  });

  it('composes the weathers that come together', () => {
    const { draws } = bip.frame({
      values: { weatherRain: 0.7, weatherFreezing: 1, weatherWind: 1 },
    });
    for (const part of ['umbrella-canopy', 'crown', 'leaf']) expect(names(draws)).toContain(part);
  });

  it('keeps still for who asks for less motion: what is worn stays, nothing falls', () => {
    for (const { values } of Object.values(WEATHERS)) {
      const { draws, quick } = bip.frame({ values, moving: false });
      expect(quick).toBe(false);
      if (values.weatherDrop || values.weatherFlake || values.weatherHeat) continue;
      for (const part of ['drop', 'splash', 'flake'] as const)
        expect(names(draws)).not.toContain(part);
    }
    const rainy = names(bip.frame({ values: { weatherRain: 0.7 }, moving: false }).draws);
    expect(rainy).toEqual(
      new Set(['umbrella-socket', 'umbrella-mast', 'umbrella-canopy', 'cloud'])
    );
  });

  it('opens an umbrella out of a robot, and plants one behind the others', () => {
    const socket = (wearer: Wearer) =>
      names(dressed(wearer).frame({ values: { weatherRain: 0.7 } }, 500).draws).has(
        'umbrella-socket'
      );
    for (const wearer of EVERY_BODY)
      expect(socket(wearer), nameOf(wearer)).toBe(/^(bip|boulon)3d$/.test(wearer.character));
  });
});

describe('the canvas asked for holds what is drawn, on every body', () => {
  const leans: Partial<ChannelValues>[] = [
    {},
    { headYaw: 1, headPitch: -1, tilt: 10, mass: 1.06 },
    { headYaw: -1, headPitch: 1, tilt: -10, armL: 14, wristL: 12 },
  ];
  it.each(EVERY_BODY.map(one => [nameOf(one), one] as const))(
    '%s, whatever the weather and the pose',
    (_name, wearer) => {
      const { frame, corners } = dressed(wearer);
      for (const [weather, { values }] of Object.entries(WEATHERS))
        for (const lean of leans)
          for (const now of MOMENTS.slice(0, 9)) {
            const arriving: Partial<ChannelValues> = { ...lean };
            const weight = now % 2 ? 1 : 0.6;
            for (const [key, value] of Object.entries(values) as [ChannelKey, number][])
              arriving[key] = value * weight;
            const { draws, framing } = frame({ values: arriving }, now);
            const worst = overflow(draws, framing, corners);
            expect(worst.by, `${weather}: ${worst.part} at ${now} ms`).toBeLessThanOrEqual(0.03);
          }
    }
  );

  it.each(EVERY_BODY.map(one => [nameOf(one), one] as const))(
    '%s, with a mark or a sign, alone and under an umbrella',
    (_name, wearer) => {
      const { frame, corners } = dressed(wearer);
      const skies: Partial<ChannelValues>[] = [{}, { weatherRain: 0.7 }, { weatherFreezing: 1 }];
      for (const values of skies)
        for (let step = 0; step <= 12; step += 1) {
          for (const glyph of ['?', '!', 'z', '…']) {
            const mark = { glyph, age: step * 340, leaving: null };
            const { draws, framing } = frame({ values, mark }, step * 340);
            const worst = overflow(draws, framing, corners);
            expect(worst.by, `${glyph} ${worst.part}`).toBeLessThanOrEqual(0.03);
          }
          for (const kind of ['tear', 'sweat', 'sparkle'] satisfies EyeAccessory[]) {
            const { draws, framing } = frame({ values, accessory: { kind, share: step / 12 } });
            const worst = overflow(draws, framing, corners);
            expect(worst.by, `${kind} ${worst.part}`).toBeLessThanOrEqual(0.03);
          }
        }
    }
  );
});

describe('what each body wears', () => {
  /** How far each corner of a garment stands from the body, in units: negative inside it. */
  it.each(EVERY_BODY.map(one => [nameOf(one), one] as const))(
    '%s has its scarf around it and its frost on it, neither floating nor buried',
    (_name, wearer) => {
      const { corners, frame } = dressed(wearer);
      const { draws } = frame({ values: { weatherCold: 0.65, weatherFreezing: 1 } }, 4000);
      const reach = (part: string) => {
        const draw = draws.find(one => one.part === part);
        if (!draw) throw new Error(`no ${part}`);
        const at = (corners.get(part) ?? []).map(([x, y, z]) =>
          [0, 1, 2].map(row => carried(draw.place, row, x, y, z))
        );
        return { low: Math.min(...at.map(p => p[2])), high: Math.max(...at.map(p => p[2])) };
      };
      const scarf = reach('scarf'),
        crown = reach('crown');
      expect(scarf.low).toBeGreaterThan(0.1);
      expect(crown.low).toBeGreaterThan(scarf.high);
      const hanging = reach('scarf-tail-long');
      expect(hanging.low, 'a scarf does not sweep the floor').toBeGreaterThan(-0.12);
    }
  );
});

describe('lightning is gentle on the eyes', () => {
  it('never flashes more than three times in any one second', () => {
    const light = (now: number) => {
      const { draws } = bip.frame({ values: { weatherStorm: 1 } }, now);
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
  const markOf = (wearer: Wearer, values: Partial<ChannelValues>) => {
    const { draws } = dressed(wearer).frame({
      values,
      mark: { glyph: '?', age: 900, leaving: null },
    });
    return seen(
      draws.find(draw => draw.part === 'mark-question')!,
      [0, 0, 0]
    );
  };
  it('above the head, over the frost, beside the umbrella', () => {
    const [x, y] = markOf(BIP, {});
    expect(Math.abs(x)).toBeLessThan(0.1);
    expect(markOf(BIP, { weatherFreezing: 1 })[1]).toBeLessThan(y - 0.15);
    expect(markOf(BIP, { weatherRain: 0.7 })[0]).toBeGreaterThan(1.2);
  });

  it('over a bow or a leaf too: nothing that stands on a head hides it', () => {
    for (const wearer of EVERY_BODY) {
      const { vertices, header } = publishedBody(wearer);
      const at = new Int16Array(vertices.buffer, vertices.byteOffset, vertices.byteLength / 2);
      let top = 0;
      for (let i = 0; i < at.length; i += 8)
        if (Math.abs((at[i] / 32767) * header.scale) < 0.2) top = Math.max(top, at[i + 2]);
      const highest = GROUND_EM - (top / 32767) * header.scale * EM_PER_UNIT;
      expect(markOf(wearer, {})[1], nameOf(wearer)).toBeLessThan(highest);
    }
  });

  it('grows as it arrives, is gone once it has left, and ignores a glyph it does not know', () => {
    const size = (mark: MarkMoment) =>
      bip.frame({ mark }).draws.reduce((sum, draw) => sum + Math.abs(draw.place[0]), 0);
    expect(size({ glyph: '!', age: 0, leaving: null })).toBe(0);
    expect(size({ glyph: '!', age: 120, leaving: null })).toBeLessThan(
      size({ glyph: '!', age: 900, leaving: null })
    );
    expect(size({ glyph: '!', age: 900, leaving: 260 })).toBe(0);
    expect(bip.frame({ mark: { glyph: '♪', age: 900, leaving: null } }).draws).toHaveLength(0);
  });
});
