import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Atmosphere } from '../atmosphere';
import { WORLD } from '../definition';
import { createCamera } from '../geometry';
import { paintFireflies } from '../art/garden-life';
import { paintLawnCell } from '../art/lawn';
import { LIFE_HOSTS, paintObjectMotion } from '../art/object-motion';
import { PLATEAU_SHADE, paintPlateauSkirt, paintPlateauStrip } from '../art/plateau';
import { paintProp } from '../art/props';
import { paintTreeShade } from '../art/trees';
import type { Season } from '../season';
import type { PropKind, WorldProp } from '../types';

afterEach(() => vi.restoreAllMocks());

/** A recording context: counts what is drawn and checks that every coordinate is finite. */
function recorder() {
  let depth = 0,
    drawn = 0;
  const finite = (...values: number[]) => {
    for (const value of values) expect(Number.isFinite(value)).toBe(true);
  };
  const mark = () => {
    drawn++;
  };
  const c = canvasContext({
    save: () => {
      depth++;
    },
    restore: () => {
      depth--;
    },
    fill: mark,
    stroke: mark,
    fillRect: (x: number, y: number, w: number, h: number) => {
      finite(x, y, w, h);
      drawn++;
    },
    drawImage: mark,
    moveTo: finite,
    lineTo: finite,
    quadraticCurveTo: finite,
    bezierCurveTo: finite,
    ellipse: (x: number, y: number, rx: number, ry: number) => {
      finite(x, y, rx, ry);
      expect(rx).toBeGreaterThanOrEqual(0);
      expect(ry).toBeGreaterThanOrEqual(0);
    },
  });
  return { c, depth: () => depth, drawn: () => drawn };
}
const DAY: Atmosphere = {
  phase: 'afternoon',
  weather: 'neutral',
  sunny: true,
  time: null,
  timezone: null,
};
const NIGHT: Atmosphere = { ...DAY, phase: 'night', sunny: false };
const RAIN: Atmosphere = { ...DAY, weather: 'rain', sunny: false };
const first = (kind: PropKind) => {
  const prop = WORLD.props.find(item => item.kind === kind);
  if (!prop) throw new Error('Missing authored ' + kind);
  return prop;
};
const keyed = (key: string) => {
  const prop = WORLD.props.find(item => item.key === key);
  if (!prop) throw new Error('Missing authored ' + key);
  return prop;
};
/** Number of drawing operations a host's small life adds in one frame. */
function life(prop: WorldProp, atmosphere: Atmosphere, reduced = false, season: Season = 'summer') {
  const { c, depth, drawn } = recorder();
  // A time at which every creature of the cycle is out: the squirrel is on its trunk.
  paintObjectMotion(
    c,
    prop,
    5 - prop.x * 0.17 - prop.y * 0.11,
    reduced,
    atmosphere,
    undefined,
    season,
    'high'
  );
  expect(depth()).toBe(0);
  return drawn();
}

describe('garden furnishings', () => {
  const kinds: PropKind[] = [
    'shrub',
    'tallgrass',
    'rock',
    'steppingstone',
    'pier',
    'rowboat',
    'scarecrow',
    'beehive',
    'birdbath',
    'pathlight',
    'garland',
    'wheelbarrow',
    'log',
    'mushrooms',
    'pinwheel',
    'flowers',
  ];
  it.each(kinds)('bakes a finite, balanced sprite of the %s in every season', kind => {
    const prop = first(kind);
    const seasons: Season[] = ['neutral', 'spring', 'summer', 'autumn', 'winter'];
    const work = seasons.map(season => {
      const { c, depth, drawn } = recorder();
      vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(c);
      const sprite = paintProp(prop, 1, false, season);
      expect(depth(), season).toBe(0);
      expect(drawn(), season).toBeGreaterThan(0);
      expect(sprite.width * sprite.height * 4).toBeLessThan(4 * 1024 * 1024);
      vi.restoreAllMocks();
      return drawn();
    });
    // What lives by the season says so: bloom leaves the borders and the shrubs in winter.
    if (kind === 'flowers') expect(work[4]).toBeLessThan(work[2]);
  });

  it('paints the gnome that the scene places, and every tone of flower and shrub', () => {
    const tones = ['sage', 'teal', 'clay', 'violet', 'amber', 'cream'] as const;
    for (const kind of ['gnome', 'flowers', 'shrub'] as const)
      for (const tone of tones) {
        const { c, depth, drawn } = recorder();
        vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(c);
        paintProp(
          {
            id: kind,
            kind,
            x: 3,
            y: 4,
            width: 0.8,
            depth: 0.8,
            height: 0.9,
            tone,
            blocking: false,
          },
          1,
          false,
          'summer'
        );
        expect(depth()).toBe(0);
        expect(drawn(), kind + ':' + tone).toBeGreaterThan(3);
        vi.restoreAllMocks();
      }
  });
});

describe('who is out, and when', () => {
  it('keeps the family and the frog in the still picture of reduced motion', () => {
    const pond = first('pond'),
      lily = keyed(LIFE_HOSTS.frog);
    expect(life(pond, DAY, true)).toBeGreaterThan(8);
    expect(life(lily, DAY, true)).toBeGreaterThan(2);
    // The pinwheel stands still but is still a pinwheel.
    expect(life(first('pinwheel'), DAY, true)).toBeGreaterThan(3);
    // Winter empties the pond of its family and the lily of its frog.
    expect(life(lily, DAY, false, 'winter')).toBe(0);
  });

  it('sends bees, dragonflies and the squirrel out on a fair day only', () => {
    const hive = first('beehive');
    expect(life(hive, DAY)).toBeGreaterThan(0);
    for (const quiet of [life(hive, NIGHT), life(hive, RAIN), life(hive, DAY, true)])
      expect(quiet).toBe(0);
    expect(life(hive, DAY, false, 'winter')).toBe(0);
    // A keyed host against its own twin without the key: the same reeds, the same trunk,
    // and nobody living there. Whatever differs is the creature.
    for (const host of [keyed(LIFE_HOSTS.dragonflies[0]), keyed(LIFE_HOSTS.squirrels[0])]) {
      const twin = { ...host, key: undefined };
      const guest = (atmosphere: Atmosphere, reduced = false, season: Season = 'summer') =>
        life(host, atmosphere, reduced, season) - life(twin, atmosphere, reduced, season);
      expect(guest(DAY), host.id).toBeGreaterThan(0);
      expect(guest(NIGHT), host.id).toBe(0);
      expect(guest(RAIN), host.id).toBe(0);
      expect(guest(DAY, true), host.id).toBe(0);
      expect(guest(DAY, false, 'winter'), host.id).toBe(0);
    }
  });

  it('draws moths to a lantern at night, never by day, in the rain or without motion', () => {
    const lamp = first('lamp');
    expect(life(lamp, NIGHT)).toBeGreaterThan(0);
    expect(life(lamp, DAY)).toBe(0);
    expect(life(lamp, { ...NIGHT, weather: 'rain' })).toBe(0);
    expect(life(lamp, NIGHT, true)).toBe(0);
  });

  it('lights fireflies after dusk in fair weather, inside the frame only', () => {
    const glade = { x: 33, y: 70 };
    const paint = (atmosphere: Atmosphere, reduced = false, season: Season = 'summer') => {
      const { c, depth, drawn } = recorder();
      let glows = 0;
      c.createRadialGradient = () => {
        glows++;
        return { addColorStop: vi.fn() };
      };
      const camera = createCamera({ width: 1200, height: 800 }, glade);
      for (let time = 0; time < 12; time += 1.5)
        paintFireflies(c, WORLD, camera, atmosphere, time, 'high', reduced, season);
      expect(depth()).toBe(0);
      expect(drawn()).toBe(glows);
      return glows;
    };
    expect(paint(NIGHT)).toBeGreaterThan(3);
    expect(paint(DAY)).toBe(0);
    expect(paint({ ...NIGHT, weather: 'rain' })).toBe(0);
    expect(paint(NIGHT, true)).toBe(0);
    expect(paint(NIGHT, false, 'winter')).toBe(0);
  });
});

describe('ground and shade', () => {
  it('tones a grass cell on the tile outline and scatters nothing outside the cell', () => {
    const points: number[][] = [];
    const { c, depth } = recorder();
    c.moveTo = (x: number, y: number) => void points.push([x, y]);
    c.lineTo = (x: number, y: number) => void points.push([x, y]);
    for (let y = 0; y < 12; y++)
      for (let x = 0; x < 12; x++) paintLawnCell(c, x, y, { x: 0, y: 0 });
    expect(depth()).toBe(0);
    expect(points.length).toBeGreaterThan(40);
    // The tone follows the grass tile's own bleed: a few pixels beyond the diamond, no more.
    for (const [x, y] of points) {
      expect(Math.abs(x)).toBeLessThanOrEqual(32 * 1.06 + 0.01);
      expect(y).toBeGreaterThanOrEqual(-2);
      expect(y).toBeLessThanOrEqual(34);
    }
  });

  it('says so when the shade has no canvas to be painted on', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
    expect(() =>
      paintTreeShade({ species: 'broadleaf', maturity: 'mature', variant: 0 }, 1, 'summer')
    ).toThrow('Canvas unavailable');
  });

  it('casts a lighter shade from bare winter branches and none of it into the mask', () => {
    const fills: string[] = [];
    const stops: string[] = [];
    const paint = (season: Season) => {
      fills.length = stops.length = 0;
      const { c } = recorder();
      c.createRadialGradient = () => ({
        addColorStop: (_offset: number, colour: string) => void stops.push(colour),
      });
      vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(c);
      const sprite = paintTreeShade(
        { species: 'broadleaf', maturity: 'mature', variant: 0 },
        1,
        season
      );
      vi.restoreAllMocks();
      const strongest = Math.max(
        ...stops.map(colour => Number(colour.split(',')[3].replace(')', '')))
      );
      return { sprite, strongest };
    };
    const summer = paint('summer'),
      winter = paint('winter');
    expect(summer.sprite.width).toBeGreaterThan(160);
    expect(summer.sprite.anchorX).toBeLessThan(summer.sprite.width / 2);
    // The shade never reaches full black, and its last stop is transparent.
    expect(summer.strongest).toBeLessThan(0.4);
    expect(winter.strongest).toBeLessThanOrEqual(summer.strongest);
    // The tree sprite itself carries no shade: the mask and the colour art share one silhouette.
    const tree = first('tree');
    const counts = [true, false].map(shadow => {
      const { c, drawn } = recorder();
      vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(c);
      paintProp(tree, 1, shadow, 'summer');
      vi.restoreAllMocks();
      return drawn();
    });
    expect(counts[0]).toBe(counts[1]);
  });

  it('paints only the stretch of the plateau faces the camera can see', () => {
    const { c } = recorder();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(c);
    const lit = paintPlateauStrip(),
      shaded = paintPlateauStrip([PLATEAU_SHADE]);
    vi.restoreAllMocks();
    const draw = (centre: { x: number; y: number }) => {
      const scene = recorder();
      const images = vi.fn();
      scene.c.drawImage = images;
      paintPlateauSkirt(
        scene.c,
        WORLD,
        createCamera({ width: 900, height: 600 }, centre),
        lit,
        shaded
      );
      expect(scene.depth()).toBe(0);
      return images.mock.calls.length;
    };
    const corner = draw({ x: WORLD.width, y: WORLD.height });
    expect(corner).toBeGreaterThan(2);
    // Twelve strips at most cover a 900-pixel view at the default zoom, on both faces.
    expect(corner).toBeLessThan(13);
    // Far from both near edges, nothing of the faces is in view.
    expect(draw({ x: 2, y: 2 })).toBe(0);
  });
});
