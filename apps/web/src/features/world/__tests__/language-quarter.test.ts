import { describe, expect, it } from 'vitest';
import { WORLD, groundAt } from '../definition';
import { compileNavigation, findRoute } from '../navigation';
import { authoredActivity } from '../activity-catalogue';
import { objectApproaches } from '../scene-interactions';
import {
  LANGUAGE_ZONE,
  QUARTER_GREEN,
  QUARTER_SQUARE,
  QUARTER_STOREFRONTS,
  frontOf,
  isQuarterProp,
  quarterVenues,
  venueOfProp,
} from '../language-quarter';
import { bakeRatio } from '../art/prop-frame';
import { project } from '../geometry';
import { treeStature, treeStyleOf } from '../tree-catalogue';
import type { Point, Rect, WorldProp } from '../types';

const nav = compileNavigation(WORLD);
const theatre = WORLD.zones.find(zone => zone.id === 'theatre');
if (!theatre) throw new Error('the theatre is the way into the quarter');
const FORECOURT = theatre.arrival;
const quarterProps = WORLD.props.filter(isQuarterProp);
const storefronts = quarterVenues().map(venue => {
  const prop = WORLD.props.find(item => item.key === 'language-' + venue);
  if (!prop) throw new Error('no storefront for ' + venue);
  return { venue, prop };
});

function overlaps(a: WorldProp, b: WorldProp): boolean {
  const gap = 1e-6;
  return (
    a.x < b.x + b.width - gap &&
    b.x < a.x + a.width - gap &&
    a.y < b.y + b.depth - gap &&
    b.y < a.y + a.depth - gap
  );
}

/** Whether a footprint lies wholly inside a rectangle. */
function within(inner: Footprint, outer: Rect): boolean {
  const depth = 'depth' in inner ? inner.depth : inner.height;
  return (
    inner.x >= outer.x &&
    inner.y >= outer.y &&
    inner.x + inner.width <= outer.x + outer.width &&
    inner.y + depth <= outer.y + outer.height
  );
}

/** Whether two rectangles share no ground. */
function apart(a: Rect, b: Rect): boolean {
  return (
    a.x >= b.x + b.width || b.x >= a.x + a.width || a.y >= b.y + b.height || b.y >= a.y + a.height
  );
}

type Footprint = Pick<WorldProp, 'x' | 'y' | 'width' | 'depth'> | Rect;

function reachable(prop: WorldProp): boolean {
  return objectApproaches(prop, FORECOURT).some(
    point => findRoute(nav, FORECOURT, point).length > 0
  );
}

/**
 * Whether a prop's box stands between a point on the ground and the camera. The camera looks
 * from the south-east: the point at (x + a, y + a, a) lands on the screen where (x, y, 0) does,
 * so the point is hidden as soon as that ray enters the box below its top.
 */
function hides(prop: WorldProp, at: Point): boolean {
  const steps = 200;
  for (let step = 1; step <= steps; step++) {
    const a = (prop.height * step) / steps;
    const x = at.x + a,
      y = at.y + a;
    if (x > prop.x && x < prop.x + prop.width && y > prop.y && y < prop.y + prop.depth) return true;
  }
  return false;
}

/** The middle of a house's door, on its south face. */
function doorOf(prop: WorldProp): Point {
  return { x: prop.x + prop.width / 2, y: prop.y + prop.depth + 0.02 };
}

describe('the language quarter of the World', () => {
  it('keeps one house per venue of the catalogue, each opening the quarter on its venue', () => {
    expect(storefronts).toHaveLength(18);
    for (const { venue, prop } of storefronts) {
      expect(venueOfProp(prop)).toBe(venue);
      expect(authoredActivity(prop.activity), venue).toEqual({
        kind: 'workspace',
        id: 'language',
        venue,
      });
      expect(prop.look, venue).toBe(QUARTER_STOREFRONTS[venue].look);
    }
  });

  it('opens every house toward the camera, onto a street a person walks from the theatre', () => {
    for (const { venue, prop } of storefronts) {
      // Every house opens south, toward the camera: a door anywhere else is never seen.
      expect(prop.facing, venue).toBe(1);
      const front = frontOf(prop);
      expect(groundAt(WORLD, front.x, front.y), venue).not.toBe('grass');
      expect(findRoute(nav, FORECOURT, front).length, venue).toBeGreaterThan(0);
      // A house is entered by its door, never through a wall or by its back.
      expect(objectApproaches(prop, FORECOURT), venue).toEqual([front]);
    }
  });

  it('keeps every door, and a person standing at it, in sight of the camera', () => {
    for (const { venue, prop } of storefronts)
      for (const point of [doorOf(prop), frontOf(prop)])
        for (const other of quarterProps) {
          if (other === prop) continue;
          expect(hides(other, point), `${venue} hidden by ${other.id}`).toBe(false);
        }
  });

  it('stands inside the World and its zone, clear of every other piece of furniture', () => {
    for (const prop of quarterProps) {
      expect(within(prop, LANGUAGE_ZONE), prop.id).toBe(true);
      for (const other of WORLD.props) {
        if (other === prop || !other.blocking || !prop.blocking) continue;
        expect(overlaps(prop, other), `${prop.id} on ${other.id}`).toBe(false);
      }
    }
    expect(within(LANGUAGE_ZONE, { x: 0, y: 0, width: WORLD.width, height: WORLD.height })).toBe(
      true
    );
    // Every other place keeps its own ground, the theatre included.
    for (const zone of WORLD.zones)
      if (zone.id !== LANGUAGE_ZONE.id) expect(apart(zone, LANGUAGE_ZONE), zone.id).toBe(true);
  });

  it('keeps the border the house keeps along the north edge, and leaves the theatre apart', () => {
    const house = WORLD.zones.filter(zone => zone.covered && zone.id !== 'theatre');
    expect(LANGUAGE_ZONE.y).toBe(Math.min(...house.map(zone => zone.y)));
    // The theatre stands in line with the private studio, a lawn away from the town.
    const studio = WORLD.zones.find(zone => zone.id === 'home');
    if (!studio) throw new Error('the house has its private studio');
    expect(theatre.y).toBe(studio.y);
    expect(theatre.y).toBeGreaterThan(LANGUAGE_ZONE.y + LANGUAGE_ZONE.height);
  });

  it('lines the streets as the town was drawn: offices up the rue Haute, bars down the grand-rue', () => {
    const at = QUARTER_STOREFRONTS;
    const westward = (...houses: (keyof typeof at)[]) =>
      houses.every(
        (house, i) => i === 0 || at[houses[i - 1]].x + at[houses[i - 1]].width <= at[house].x
      );
    // The rue Haute: the station, the post office and the hotel west of the clinic.
    for (const house of ['station', 'post_office', 'hotel'] as const)
      expect(at[house].y).toBe(at.clinic.y);
    expect(
      westward('station', 'post_office', 'hotel', 'clinic', 'agency', 'coworking', 'noodles')
    ).toBe(true);
    // The grand-rue: the tapas bar, the pub and the tea house where the station stood.
    for (const house of ['tapas', 'pub', 'teahouse'] as const)
      expect(at[house].y).toBe(at.bookshop.y);
    expect(westward('tapas', 'pub', 'teahouse', 'bookshop', 'boutique', 'bakery', 'pharmacy')).toBe(
      true
    );
    // The Grand-Place: the café and the trattoria alone on their row, room left before them.
    const row = quarterVenues().filter(
      venue => at[venue].kind === 'storefront' && at[venue].y === at.cafe.y
    );
    expect(row.sort()).toEqual(['cafe', 'trattoria']);
    expect(westward('cafe', 'trattoria')).toBe(true);
    expect(at.market.x + at.market.width).toBeLessThan(at.cafe.x);
  });

  it('lays the whole town on the paving of the house walks, the green at its entrance aside', () => {
    const inside = (x: number, y: number, rect: Rect) =>
      x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height;
    const trunks = quarterProps.filter(prop => prop.kind === 'tree');
    const bottom = QUARTER_SQUARE.y + QUARTER_SQUARE.height;
    for (let y = LANGUAGE_ZONE.y; y < bottom; y++)
      for (let x = LANGUAGE_ZONE.x; x < LANGUAGE_ZONE.x + LANGUAGE_ZONE.width; x++) {
        const turf = trunks.some(tree => Math.floor(tree.x) === x && Math.floor(tree.y) === y);
        const green = inside(x + 0.5, y + 0.5, QUARTER_GREEN) || turf;
        expect(groundAt(WORLD, x + 0.5, y + 0.5), `${x},${y}`).toBe(green ? 'grass' : 'path');
      }
    const bandstand = quarterProps.find(prop => prop.kind === 'bandstand');
    expect(bandstand && within(bandstand, QUARTER_GREEN)).toBe(true);
  });

  it('plants no tree before a stall or the kiosk, its crown over their awning or roof', () => {
    // A tree standing before a stall tangles its crown with the awning, whichever the renderer
    // draws first (owner's review, 20 Nov). The crown as the camera sees it: as wide as its
    // species paints it beside the trunk, from its top down about its width; the stall's box,
    // footprint to roof, projected. Before it: south of its front, or east of its side.
    const before = (tree: WorldProp, stand: WorldProp) =>
      tree.y >= stand.y + stand.depth || tree.x >= stand.x + stand.width;
    const meets = (a: Rect, b: Rect) =>
      a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
    const crown = (tree: WorldProp): Rect => {
      const { tall, wide } = treeStature(treeStyleOf(tree));
      const foot = project({ x: tree.x + tree.width / 2, y: tree.y + tree.depth / 2 });
      return { x: foot.x - wide, y: foot.y - tall, width: 2 * wide, height: 1.6 * wide };
    };
    const box = (prop: WorldProp): Rect => {
      const left = project({ x: prop.x, y: prop.y + prop.depth }).x,
        right = project({ x: prop.x + prop.width, y: prop.y }).x,
        top = project({ x: prop.x, y: prop.y }, prop.height).y,
        bottom = project({ x: prop.x + prop.width, y: prop.y + prop.depth }).y;
      return { x: left, y: top, width: right - left, height: bottom - top };
    };
    const stands = WORLD.props.filter(prop => prop.kind === 'marketStall' || prop.kind === 'kiosk');
    const trees = WORLD.props.filter(prop => prop.kind === 'tree');
    expect(stands.length).toBeGreaterThan(2);
    const covered = stands.flatMap(stand =>
      trees
        .filter(tree => before(tree, stand) && meets(crown(tree), box(stand)))
        .map(tree => tree.id + ' before ' + stand.id)
    );
    expect(covered).toEqual([]);
  });

  it('arrives by the gate, a walk from the forecourt', () => {
    expect(groundAt(WORLD, LANGUAGE_ZONE.arrival.x, LANGUAGE_ZONE.arrival.y)).not.toBe('grass');
    expect(findRoute(nav, FORECOURT, LANGUAGE_ZONE.arrival).length).toBeGreaterThan(0);
    const gate = WORLD.props.find(prop => prop.key === 'language-sign');
    expect(gate && authoredActivity(gate.activity)).toEqual({ kind: 'workspace', id: 'language' });
  });

  it('gathers the quarter around a square whose fountain a person can walk around', () => {
    const fountain = quarterProps.find(prop => prop.kind === 'piazzaFountain');
    if (!fountain) throw new Error('the square has no fountain');
    expect(fountain.x).toBeGreaterThan(QUARTER_SQUARE.x);
    expect(fountain.x + fountain.width).toBeLessThan(QUARTER_SQUARE.x + QUARTER_SQUARE.width);
    expect(fountain.y).toBeGreaterThan(QUARTER_SQUARE.y);
    expect(fountain.y + fountain.depth).toBeLessThan(QUARTER_SQUARE.y + QUARTER_SQUARE.height);
    const sides = objectApproaches(fountain, FORECOURT);
    expect(sides).toHaveLength(4);
    for (const side of sides)
      expect(findRoute(nav, FORECOURT, side).length, JSON.stringify(side)).toBeGreaterThan(0);
  });

  it('reaches every authored piece of the quarter from the forecourt', () => {
    for (const prop of quarterProps.filter(item => item.activity))
      expect(reachable(prop), prop.id).toBe(true);
  });
});

describe('the quarter in the texture budget', () => {
  it('bakes its houses at no more than 1.5 texels a pixel, the furniture at its quality', () => {
    const house = WORLD.props.find(prop => prop.kind === 'storefront');
    const chair = WORLD.props.find(prop => prop.kind === 'chair');
    if (!house || !chair) throw new Error('the World has a house and a chair');
    expect(bakeRatio(house, 'high')).toBe(1.5);
    expect(bakeRatio(house, 'balanced')).toBe(1.5);
    expect(bakeRatio(chair, 'high')).toBe(2);
    expect(bakeRatio(chair, 'balanced')).toBe(1.5);
  });
});
