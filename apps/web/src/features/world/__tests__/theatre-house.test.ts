import { describe, expect, it } from 'vitest';
import { WORLD } from '../definition';
import { compileNavigation, findRoute, isWalkable } from '../navigation';
import { compilePoseSlots } from '../pose-slots';
import { GHOST_LIGHT, footlights } from '../art/theatre';
import { ownMeasures } from '../art/oriented';
import { LIA_HAUNTS, locateHaunt } from '../lia-life';
import { createSimulation } from '../simulation';

const navigation = compileNavigation(WORLD);
const theatre = WORLD.zones.find(zone => zone.id === 'theatre')!;
const stage = WORLD.props.find(prop => prop.key === 'theatre-stage')!;
const inside = (x: number, y: number) =>
  x > theatre.x && x < theatre.x + theatre.width && y > theatre.y && y < theatre.y + theatre.height;

describe('the house of the little theatre', () => {
  it('stands its two far walls at full height and keeps the two near ones low', () => {
    const walls = WORLD.props.filter(
      prop =>
        prop.kind === 'partition' &&
        prop.x >= theatre.x &&
        prop.x < theatre.x + theatre.width &&
        prop.y >= theatre.y &&
        prop.y < theatre.y + theatre.height
    );
    const last = theatre.y + theatre.height - 1;
    const back = walls.filter(wall => wall.y === theatre.y),
      left = walls.filter(wall => wall.x === theatre.x && wall.y > theatre.y && wall.y < last),
      near = walls.filter(
        wall => wall.y === last || (wall.x === theatre.x + theatre.width - 1 && wall.y > theatre.y)
      );
    expect(back).toHaveLength(theatre.width);
    expect(left).toHaveLength(theatre.height - 2);
    // The far side of a room is a wall, as everywhere in the house; a parapet there
    // reads as a wall that is missing.
    for (const wall of [...back, ...left]) expect(wall.height, wall.id).toBeGreaterThan(2.5);
    expect(new Set(left.map(wall => wall.wallFinish))).toEqual(
      new Set(back.map(wall => wall.wallFinish))
    );
    // The near sides are cut low: the house is seen into, and the stage from the door.
    expect(near.length).toBeGreaterThan(theatre.height);
    for (const wall of near) expect(wall.height, wall.id).toBeLessThan(1.5);
  });

  it('seats twelve, facing the stage, each seat reached from the entrance', () => {
    const rows = WORLD.props.filter(prop => prop.kind === 'theatreSeats');
    expect(rows).toHaveLength(4);
    const seats = compilePoseSlots(WORLD).filter(slot => rows.some(row => row.id === slot.prop));
    expect(seats).toHaveLength(12);
    for (const seat of seats) {
      expect(seat.kind, seat.id).toBe('sit');
      // The stage lies to the west: a spectator looks that way and enters the row from it.
      expect(seat.facing, seat.id).toBe(2);
      expect(seat.position.x, seat.id).toBeGreaterThan(stage.x + stage.width);
      expect(seat.approach.x, seat.id).toBeLessThan(seat.position.x);
      expect(inside(seat.approach.x, seat.approach.y), seat.id).toBe(true);
      expect(isWalkable(navigation, seat.approach), seat.id).toBe(true);
      expect(findRoute(navigation, theatre.arrival, seat.approach).length, seat.id).toBeGreaterThan(
        0
      );
    }
  });

  it('keeps the centre aisle open from the door to the foot of the stage', () => {
    const carpet = WORLD.props.find(prop => prop.kind === 'theatreCarpet')!;
    expect(carpet.blocking).toBe(false);
    for (let y = Math.ceil(carpet.y); y < carpet.y + carpet.depth; y++)
      for (let x = Math.ceil(carpet.x); x < carpet.x + carpet.width; x++)
        expect(isWalkable(navigation, { x: x + 0.5, y: y + 0.5 }), `${x},${y}`).toBe(true);
    const foot = { x: stage.x + stage.width + 0.5, y: carpet.y + carpet.depth / 2 };
    expect(findRoute(navigation, theatre.arrival, foot).length).toBeGreaterThan(0);
  });

  it('furnishes the wings and frames the door without closing the room', () => {
    for (const kind of ['costumerack', 'proptrunk', 'spotlight', 'stanchion'] as const) {
      const props = WORLD.props.filter(prop => prop.kind === kind);
      expect(props.length, kind).toBeGreaterThan(0);
      for (const prop of props)
        expect(inside(prop.x + prop.width / 2, prop.y + prop.depth / 2), prop.id).toBe(true);
    }
    for (const zone of WORLD.zones)
      expect(findRoute(navigation, theatre.arrival, zone.arrival).length, zone.id).toBeGreaterThan(
        0
      );
  });

  it('lights the empty stage from its own furniture', () => {
    // The footlights run along the stage's own front, whichever way the stage faces its hall.
    const own = ownMeasures(stage);
    const lights = footlights(stage);
    expect(lights).toHaveLength(8);
    for (const x of lights) {
      expect(x).toBeGreaterThan(0);
      expect(x).toBeLessThan(own.width);
    }
    expect(new Set(lights).size).toBe(lights.length);
    expect(GHOST_LIGHT.x).toBeGreaterThan(0);
    expect(GHOST_LIGHT.x).toBeLessThan(own.width);
    expect(GHOST_LIGHT.y).toBeGreaterThan(0);
    expect(GHOST_LIGHT.y).toBeLessThan(own.depth);
  });

  it('gives LIA a seat in the house and a look at the wings', () => {
    const sim = createSimulation(WORLD, 3);
    const seat = locateHaunt(
      sim,
      LIA_HAUNTS.find(haunt => haunt.id === 'theatre-seat')!
    );
    expect(seat?.seat?.kind).toBe('sit');
    expect(seat?.stands.length).toBeGreaterThan(0);
    const wings = locateHaunt(
      sim,
      LIA_HAUNTS.find(haunt => haunt.id === 'wings')!
    );
    expect(wings?.stands.length).toBeGreaterThan(0);
    expect(inside(wings!.focus.x, wings!.focus.y)).toBe(true);
  });
});
