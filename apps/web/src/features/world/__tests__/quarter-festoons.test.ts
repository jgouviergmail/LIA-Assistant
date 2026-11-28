/**
 * Strings of lights in the language quarter (owner's request, 21 Nov): « des guirlandes illuminées
 * dans le quartier des langues, comme sur le bord de la terrasse : autour du toit du kiosque, sur
 * les bords des toits des bâtiments, sur la guirlande du portail d'entrée ».
 */
import { describe, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { paintAtmosphere, paintGroundLights } from '../art/atmosphere';
import {
  BULB_COLOURS,
  BULB_DROP,
  festoonBulbs,
  hooksAlong,
  spanBulbs,
  type Festoon,
  type Hook,
} from '../art/festoon';
import { garlandBulbs } from '../art/garden-decor';
import {
  bandstandBulbs,
  bandstandEaves,
  bandstandFestoon,
  gateBulbs,
  kioskFestoons,
} from '../art/language-quarter';
import {
  houseFestoon,
  measuresOf,
  roofLine,
  streetEdge,
  type RoofLine,
} from '../art/quarter-roofs';
import { NEUTRAL_ATMOSPHERE } from '../atmosphere';
import { WORLD } from '../definition';
import { createCamera } from '../geometry';
import { HOUSE_SCALE, venueOfProp } from '../language-quarter';
import type { WorldDefinition, WorldProp } from '../types';

const props = (kind: WorldProp['kind']) => WORLD.props.filter(prop => prop.kind === kind);
const houses = props('storefront');
const only = (kind: WorldProp['kind']): WorldProp => {
  const [prop] = props(kind);
  if (!prop) throw new Error('Missing authored ' + kind);
  return prop;
};

function festoonOf(house: WorldProp): Festoon {
  const festoon = houseFestoon(house);
  if (!festoon) throw new Error('No string on ' + house.id);
  return festoon;
}

function lineOf(house: WorldProp): RoofLine {
  const venue = venueOfProp(house);
  if (!venue) throw new Error('No venue for ' + house.id);
  return roofLine(house.look ?? 'civic', measuresOf(house), venue);
}

/** How many halos and pools the night paints for a world holding `subset` alone. */
function nightDraws(subset: WorldProp[]): number {
  const world: WorldDefinition = { ...WORLD, props: subset };
  const camera = { ...createCamera({ width: 4000, height: 3000 }, subset[0]), zoom: 0.2 };
  const drawImage = vi.fn(),
    c = canvasContext({ drawImage });
  const glow = {
    canvas: document.createElement('canvas'),
    width: 64,
    height: 64,
    anchorX: 32,
    anchorY: 32,
  };
  const night = { ...NEUTRAL_ATMOSPHERE, phase: 'night' as const };
  paintGroundLights(c, world, camera, night, glow);
  paintAtmosphere(c, world, camera, night, 0, 'low', true, glow);
  return drawImage.mock.calls.length;
}

describe('a string of lights', () => {
  const a: Hook = { x: 0, y: 1, z: 3 },
    b: Hook = { x: 4, y: 1, z: 3 };

  it('hangs a bulb under each inner point of its span, none at its hooks, in turn of colour', () => {
    const bulbs = spanBulbs(a, b, 0.5, 4);
    expect(bulbs.map(bulb => bulb.x)).toEqual([1, 2, 3]);
    // The middle one hangs lowest: the span's sag, and its own drop under the wire.
    expect(bulbs[1].z).toBeCloseTo(3 - 0.5 - BULB_DROP);
    expect(bulbs[0].z).toBeGreaterThan(bulbs[1].z);
    expect(bulbs.map(bulb => bulb.hue)).toEqual([0, 1, 2]);
  });

  it('runs its colours on from one span to the next, about `spacing` apart', () => {
    const festoon: Festoon = { hooks: [a, b, { x: 8, y: 1, z: 3 }], sag: 0.2, spacing: 1 };
    const bulbs = festoonBulbs(festoon);
    expect(bulbs).toHaveLength(6);
    expect(bulbs.map(bulb => bulb.hue)).toEqual([0, 1, 2, 3, 0, 1]);
    for (const bulb of bulbs) expect(bulb.hue).toBeLessThan(BULB_COLOURS.length);
  });

  it('puts a hook at each corner of a line and more between, no swag much longer than asked', () => {
    const hooks = hooksAlong([a, b, { x: 4, y: 3, z: 3 }], 1.5);
    expect(hooks[0]).toEqual(a);
    expect(hooks).toContainEqual(b);
    expect(hooks.at(-1)).toEqual({ x: 4, y: 3, z: 3 });
    for (let i = 1; i < hooks.length; i++) {
      const reach = Math.hypot(hooks[i].x - hooks[i - 1].x, hooks[i].y - hooks[i - 1].y);
      expect(reach).toBeLessThanOrEqual(1.5 * 1.5);
    }
  });

  it("keeps the terrace's festoon where it hung: the quarter's strings borrow it", () => {
    const garland = props('garland')[0];
    const bulbs = garlandBulbs(garland);
    expect(bulbs).toHaveLength(Math.max(4, Math.round(garland.width / 0.62)) - 1);
    expect(bulbs[0].x).toBeCloseTo(0.05 + (garland.width - 0.1) / (bulbs.length + 1));
  });
});

describe('the houses of the quarter', () => {
  it('each hang a string along their roof, from one end of the front to the other', () => {
    expect(houses).toHaveLength(16);
    for (const house of houses) {
      const festoon = festoonOf(house);
      const xs = festoon.hooks.map(hook => hook.x);
      expect(Math.min(...xs), house.id).toBeLessThanOrEqual(0.01);
      expect(Math.max(...xs), house.id).toBeGreaterThanOrEqual(house.width - 0.01);
      // Every hook stands at the street front of the house, never inside it.
      for (const hook of festoon.hooks) expect(hook.y, house.id).toBeGreaterThan(house.depth);
      expect(festoonBulbs(festoon).length, house.id).toBeGreaterThanOrEqual(8);
    }
  });

  it("hang their string from the roof's edge the street sees, never down the wall", () => {
    for (const house of houses) {
      const line = lineOf(house);
      const hooks = festoonOf(house).hooks.map(hook => hook.z / HOUSE_SCALE);
      const low = Math.min(...hooks);
      // A slope's foot falls a little below its eave as it reaches out; a parapet stands on it.
      if (line.edge === 'parapet') expect(low, house.id).toBeCloseTo(line.eave + line.parapet);
      else expect(low, house.id).toBeGreaterThan(line.eave - 0.35);
      expect(Math.max(...hooks), house.id).toBeLessThanOrEqual(line.ridge);
    }
  });

  it('follow what each roof shows the street: its rakes, its flared eaves, its parapet', () => {
    const edges = new Map(houses.map(house => [venueOfProp(house), lineOf(house).edge]));
    expect(edges.get('bakery')).toBe('rakes');
    expect(edges.get('teahouse')).toBe('flared');
    expect(edges.get('noodles')).toBe('flared');
    expect(edges.get('clinic')).toBe('parapet');
    expect(edges.get('pub')).toBe('parapet');
    expect(edges.get('hotel')).toBe('lip');
    expect(edges.get('coworking')).toBe('wall');
    // The gable turned to the street climbs to its ridge and down again.
    const bakery = houses.find(house => venueOfProp(house) === 'bakery');
    if (!bakery) throw new Error('Missing bakery');
    const rakes = streetEdge(measuresOf(bakery), lineOf(bakery)).map(([, , z]) => z);
    expect(rakes[1]).toBeGreaterThan(rakes[0]);
    expect(rakes[1]).toBeGreaterThan(rakes[2]);
  });

  it('light every bulb of their string at night, beside the lantern by their door', () => {
    for (const house of houses.slice(0, 3)) {
      const bulbs = festoonBulbs(festoonOf(house)).length;
      // The lantern: its pool on the street and its halo; a halo for each bulb.
      expect(nightDraws([house]), house.id).toBe(2 + bulbs);
    }
  });
});

describe('the square', () => {
  it("hangs a swag under each side of the bandstand's roof turned to the camera", () => {
    const bandstand = only('bandstand');
    const festoon = bandstandFestoon(bandstand);
    // Three sides face the camera: four hooks, at its eaves' corners.
    expect(festoon.hooks).toHaveLength(4);
    for (const hook of festoon.hooks) {
      expect(hook.z).toBeCloseTo(bandstandEaves(bandstand) - 0.08);
      // Every hook on the side of the roof the camera sees, before its middle.
      expect(hook.x + hook.y).toBeGreaterThan(bandstand.width / 2 + bandstand.depth / 2);
    }
    expect(bandstandBulbs(bandstand).length).toBeGreaterThanOrEqual(9);
  });

  it("runs strings down the tourist office's dome, none before the « i » under its rim", () => {
    const kiosk = only('kiosk');
    const festoons = kioskFestoons(kiosk);
    expect(festoons.length).toBeGreaterThanOrEqual(3);
    const rim = kiosk.height - 0.85;
    for (const bulb of festoons.flatMap(festoonBulbs)) expect(bulb.z).toBeGreaterThan(rim - 0.1);
    expect(nightDraws([kiosk])).toBe(festoons.flatMap(festoonBulbs).length);
  });

  it("hangs a bulb between each two pennants of the gate's line, lit at night", () => {
    const gate = only('languageSign');
    const bulbs = gateBulbs(gate);
    expect(bulbs).toHaveLength(15);
    // Midway across the street the line sags lowest, and stays above a person's head.
    const middle = bulbs[7];
    expect(middle.y).toBeCloseTo(gate.depth / 2);
    for (const bulb of bulbs) expect(bulb.z).toBeGreaterThanOrEqual(middle.z - 1e-9);
    expect(middle.z).toBeGreaterThan(2.2);
    // Two lanterns, a pool and a halo each; a halo for each bulb.
    expect(nightDraws([gate])).toBe(4 + bulbs.length);
  });
});
