import { describe, expect, it } from 'vitest';
import { WORLD, groundAt, onSite } from '../definition';
import { PIER, POND } from '../house-layout';
import { compileNavigation, findRoute, isWalkable } from '../navigation';
import { compilePoseSlots } from '../pose-slots';
import { isSheltered } from '../shelter';
import { CosmeticScene } from '../cosmetic-scene';
import { createCamera, project } from '../geometry';
import { GNOME_SECONDS, GNOME_STATIONS, gnomeAt, gnomeStation } from '../world-life';
import { LIFE_HOSTS } from '../art/object-motion';
import { garlandBulbs } from '../art/garden-decor';
import { treeStature, treeStyleOf } from '../tree-catalogue';
import { NEUTRAL_ATMOSPHERE } from '../atmosphere';
import type { Rect, WorldProp } from '../types';

const navigation = compileNavigation(WORLD);
const cellsOf = (prop: WorldProp) => {
  const cells: { x: number; y: number }[] = [];
  for (let y = Math.floor(prop.y); y < Math.ceil(prop.y + prop.depth); y++)
    for (let x = Math.floor(prop.x); x < Math.ceil(prop.x + prop.width); x++) cells.push({ x, y });
  return cells;
};
/** Distance in tiles from a cell to the nearest cell of a walk, the terrace or a seat. */
function toPurpose(cell: { x: number; y: number }): number {
  let best = Infinity;
  for (let dy = -3; dy <= 3; dy++)
    for (let dx = -3; dx <= 3; dx++) {
      const x = cell.x + dx,
        y = cell.y + dy;
      if (x < 0 || y < 0 || x >= WORLD.width || y >= WORLD.height) continue;
      const ground = groundAt(WORLD, x, y);
      const seat = WORLD.props.some(
        prop =>
          ['bench', 'vegetable', 'pier'].includes(prop.kind) &&
          x >= Math.floor(prop.x) &&
          x < Math.ceil(prop.x + prop.width) &&
          y >= Math.floor(prop.y) &&
          y < Math.ceil(prop.y + prop.depth)
      );
      if (ground === 'path' || ground === 'deck' || seat) best = Math.min(best, Math.hypot(dx, dy));
    }
  return best;
}

describe('garden lights', () => {
  const lanterns = WORLD.props.filter(prop => prop.kind === 'lamp');
  const low = WORLD.props.filter(prop => prop.kind === 'pathlight');
  const festoons = WORLD.props.filter(prop => prop.kind === 'garland');

  it('stands every lantern on turf beside a route or a stopping place, never on the way', () => {
    expect(lanterns.length).toBeGreaterThanOrEqual(12);
    for (const lamp of lanterns) {
      const cells = cellsOf(lamp);
      expect(cells, lamp.id).toHaveLength(1);
      expect(groundAt(WORLD, cells[0].x, cells[0].y), lamp.id).toBe('grass');
      expect(isSheltered(WORLD, { x: cells[0].x + 0.5, y: cells[0].y + 0.5 }), lamp.id).toBe(false);
      // Placed with a purpose: a walk, the terrace or a seat is within two steps.
      expect(toPurpose(cells[0]), lamp.id).toBeLessThanOrEqual(2.3);
      expect(lamp.blocking, lamp.id).toBe(true);
    }
  });

  it('marks the near edge of the walks with low lights that block nobody', () => {
    expect(low.length).toBeGreaterThanOrEqual(6);
    for (const light of low) {
      const [cell] = cellsOf(light);
      expect(groundAt(WORLD, cell.x, cell.y), light.id).toBe('grass');
      expect(toPurpose(cell), light.id).toBeLessThanOrEqual(1.5);
      expect(light.blocking, light.id).toBe(false);
      expect(light.height).toBeLessThan(1);
    }
  });

  it('strings the festoons along the lawn edge of the terrace and leaves the gate open', () => {
    expect(festoons).toHaveLength(4);
    const terrace = WORLD.zones.find(zone => zone.id === 'terrace')!;
    for (const garland of festoons) {
      // On the first row of turf, outside the deck it lights.
      expect(garland.y).toBeGreaterThanOrEqual(terrace.y + terrace.height);
      expect(garland.y).toBeLessThan(terrace.y + terrace.height + 1);
      for (const cell of cellsOf(garland))
        expect(groundAt(WORLD, cell.x, cell.y), garland.id).toBe('grass');
      const bulbs = garlandBulbs(garland);
      expect(bulbs.length).toBeGreaterThan(10);
      // The wire sags between its posts and never dips to head height.
      expect(Math.min(...bulbs.map(bulb => bulb.z))).toBeGreaterThan(1.9);
      expect(Math.max(...bulbs.map(bulb => bulb.z))).toBeLessThan(garland.height);
    }
    const walk = onSite({ x: 30, y: 55 });
    expect(festoons.some(g => g.x < walk.x + 3 && g.x + g.width > walk.x)).toBe(false);
  });

  it('joins two spans of a run on one post, and plants no post beside another', () => {
    // A span carries a post at each end, the last one a tenth of a tile thick.
    const POST = 0.1;
    const posts = [...festoons]
      .sort((a, b) => a.x - b.x)
      .flatMap(garland => [garland.x, garland.x + garland.width - POST]);
    const places = [...new Set(posts.map(x => x.toFixed(2)))].map(Number);
    // Four spans in two runs: three posts a run, the middle one shared.
    expect(posts).toHaveLength(8);
    expect(places).toHaveLength(6);
    for (let index = 1; index < places.length; index++)
      expect(places[index] - places[index - 1], String(places[index])).toBeGreaterThan(5);
    for (const garland of festoons) expect(garland.y).toBe(festoons[0].y);
  });
});

describe('the terrace deck', () => {
  it('is whole: no walk is laid over a board of it', () => {
    const terrace = WORLD.zones.find(zone => zone.id === 'terrace')!;
    for (let y = terrace.y; y < terrace.y + terrace.height; y++)
      for (let x = terrace.x; x < terrace.x + terrace.width; x++)
        expect(groundAt(WORLD, x, y), `${x},${y}`).toBe('deck');
    // The walks start on the first row of ground past its edges.
    expect(groundAt(WORLD, terrace.x + terrace.width, terrace.y + 3)).toBe('path');
    const gate = onSite({ x: 31, y: terrace.y + terrace.height });
    expect(groundAt(WORLD, gate.x, gate.y)).toBe('path');
  });
});

describe('the pond and its boardwalk', () => {
  it('lets a walker reach the end of the boardwalk and nowhere else on the water', () => {
    // Plain rectangles: the authored constants are literal, their cells are numbers.
    const pier: Rect = onSite({ ...PIER });
    for (let x = pier.x; x < pier.x + pier.width; x++)
      expect(isWalkable(navigation, { x: x + 0.5, y: pier.y + 0.5 })).toBe(true);
    const end = { x: pier.x + 0.5, y: pier.y + 0.5 };
    expect(findRoute(navigation, WORLD.spawn, end).length).toBeGreaterThan(0);
    const pond: Rect = onSite({ ...POND });
    let water = 0;
    for (let y = pond.y; y < pond.y + POND.height; y++)
      for (let x = pond.x; x < pond.x + POND.width; x++) {
        const onPier = y === pier.y && x >= pier.x && x < pier.x + pier.width;
        if (groundAt(WORLD, x, y) !== 'water') continue;
        water++;
        expect(onPier).toBe(false);
        expect(isWalkable(navigation, { x: x + 0.5, y: y + 0.5 })).toBe(false);
      }
    expect(water).toBeGreaterThan(50);
    const board = WORLD.props.find(prop => prop.key === 'pond-pier')!;
    // Flat and supported by the pond: it is painted over the water and under every walker.
    expect(board.height).toBeLessThan(0.1);
    expect(board.blocking).toBe(false);
    expect(WORLD.props.find(prop => prop.id === board.support)?.kind).toBe('pond');
  });

  it('keeps every seat reachable and every authored host of a small life in place', () => {
    for (const slot of compilePoseSlots(WORLD))
      expect(findRoute(navigation, WORLD.spawn, slot.approach).length, slot.id).toBeGreaterThan(0);
    const keys = new Set(WORLD.props.map(prop => prop.key));
    for (const key of [LIFE_HOSTS.frog, ...LIFE_HOSTS.dragonflies, ...LIFE_HOSTS.squirrels])
      expect(keys.has(key), key).toBe(true);
    expect(WORLD.props.find(prop => prop.key === LIFE_HOSTS.frog)?.kind).toBe('waterlily');
    for (const key of LIFE_HOSTS.squirrels)
      expect(WORLD.props.find(prop => prop.key === key)?.tree?.maturity).toBe('grand');
  });
});

describe('the garden gnome', () => {
  it('visits every station in turn and always stands in the open, on turf or on the town paving', () => {
    const stations = new Set<number>();
    for (let visit = 0; visit < GNOME_STATIONS; visit++) {
      const time = visit * GNOME_SECONDS + 1;
      stations.add(gnomeStation(time));
      const gnome = gnomeAt(WORLD, time)!;
      expect(gnome.blocking).toBe(false);
      const cell = { x: gnome.x + gnome.width / 2, y: gnome.y + gnome.depth / 2 };
      expect(isWalkable(navigation, cell), 'station ' + gnomeStation(time)).toBe(true);
      expect(['grass', 'path']).toContain(groundAt(WORLD, Math.floor(cell.x), Math.floor(cell.y)));
    }
    expect(stations.size).toBe(GNOME_STATIONS);
    expect(gnomeStation(Number.NaN)).toBe(0);
  });

  it('is always found in the open, in the garden or about the town, clear of the trees in front', () => {
    const places = ['garden', 'language-quarter'].map(
      id => WORLD.zones.find(zone => zone.id === id)!
    );
    const trees = WORLD.props.filter(prop => prop.kind === 'tree');
    for (let visit = 0; visit < GNOME_STATIONS; visit++) {
      const time = visit * GNOME_SECONDS + 1;
      const gnome = gnomeAt(WORLD, time)!;
      const centre = { x: gnome.x + gnome.width / 2, y: gnome.y + gnome.depth / 2 };
      const station = 'station ' + gnomeStation(time);
      const within = places.some(
        place =>
          centre.x > place.x &&
          centre.x < place.x + place.width &&
          centre.y > place.y &&
          centre.y < place.y + place.height
      );
      expect(within, station).toBe(true);
      // The little figure as the screen shows it: its foot, its width, its pointed hat.
      const foot = project(centre);
      const body = { left: foot.x - 14, right: foot.x + 14, top: foot.y - 34, bottom: foot.y };
      for (const tree of trees) {
        const base = { x: tree.x + tree.width / 2, y: tree.y + tree.depth / 2 };
        // Painted after the gnome, so over it: a tree nearer the viewer.
        if (base.x + base.y <= centre.x + centre.y) continue;
        // A stature is the drawn tree: its height, and how far the crown reaches each side.
        const { tall, wide } = treeStature(treeStyleOf(tree));
        const at = project(base);
        const hidden =
          at.x - wide < body.right &&
          at.x + wide > body.left &&
          at.y - tall < body.bottom &&
          at.y > body.top;
        expect(hidden, `${station} behind the tree at ${base.x},${base.y}`).toBe(false);
      }
    }
  });

  it('is never seen moving: it changes station only while both places are off screen', () => {
    const scene = new CosmeticScene(WORLD);
    const first = gnomeAt(WORLD, 1)!;
    const watching = createCamera({ width: 800, height: 600 }, first);
    const elsewhere = createCamera({ width: 800, height: 600 }, WORLD.spawn);
    const sample = (time: number, camera: typeof watching) =>
      scene.sample(time, NEUTRAL_ATMOSPHERE, 'balanced', false, time * 1000, camera, WORLD.spawn);
    sample(1, watching);
    expect(scene.gnome).toMatchObject({ x: first.x, y: first.y });
    // Its time to leave has come, but someone is looking.
    sample(GNOME_SECONDS + 1, watching);
    expect(scene.gnome).toMatchObject({ x: first.x, y: first.y });
    sample(GNOME_SECONDS + 2, elsewhere);
    const second = gnomeAt(WORLD, GNOME_SECONDS + 2)!;
    expect(scene.gnome).toMatchObject({ x: second.x, y: second.y });
    expect(second.x).not.toBe(first.x);
    expect(scene.roaming.map(prop => prop.id)).toContain('ambient-gnome');
    scene.clear();
    expect(scene.gnome).toBeNull();
  });
});

describe('what gives a turn stands in sight', () => {
  const trees = WORLD.props.filter(prop => prop.kind === 'tree');
  /** The tree, nearer the viewer, whose crown covers the middle of an object; null when none does. */
  function hiddenBy(prop: { x: number; y: number; width: number; depth: number; height: number }) {
    const centre = { x: prop.x + prop.width / 2, y: prop.y + prop.depth / 2 };
    const heart = project(centre, prop.height / 2);
    for (const tree of trees) {
      const base = { x: tree.x + tree.width / 2, y: tree.y + tree.depth / 2 };
      // Painted after the object, so over it: a tree nearer the viewer.
      if (base.x + base.y <= centre.x + centre.y) continue;
      const { tall, wide } = treeStature(treeStyleOf(tree));
      const at = project(base);
      // The crown as an oval above the bare trunk: what it covers is not seen.
      const across = (heart.x - at.x) / (wide * 0.9),
        up = (heart.y - (at.y - tall * 0.62)) / (tall * 0.38);
      if (across * across + up * up < 1) return `${base.x},${base.y}`;
    }
    return null;
  }

  it('keeps every object with a show of its own clear of the crowns in front of it', () => {
    const shows = WORLD.props.filter(prop =>
      [
        'scarecrow',
        'flamingo',
        'molehill',
        'nomolesign',
        'birdbath',
        'pinwheel',
        'beehive',
      ].includes(prop.kind)
    );
    expect(shows.length).toBeGreaterThan(10);
    for (const prop of shows) expect(hiddenBy(prop), prop.id + ' behind a tree').toBeNull();
  });

  it('sees an object a crown does hide: the scarecrow where it used to stand', () => {
    const scarecrow = WORLD.props.find(prop => prop.kind === 'scarecrow')!;
    const garden = WORLD.zones.find(zone => zone.id === 'garden')!;
    // Two tiles up the diagonal from a flowering tree, exactly behind its crown.
    const before = { ...scarecrow, x: 13.2 + garden.x - 5, y: 57.2 };
    expect(hiddenBy(before)).not.toBeNull();
  });
});
