import { describe, expect, it } from 'vitest';
import { bandstandEaves, bandstandRadius } from '../art/language-quarter';
import { HEAD_TOP } from '../art/person';
import { project } from '../geometry';
import { WORLD } from '../definition';
import { compileNavigation, findRoute, isWalkable } from '../navigation';
import { compilePoseSlots } from '../pose-slots';
import {
  BANDSTAND_FLOOR,
  LANGUAGE_ZONE,
  QUARTER_STOREFRONTS,
  frontOf,
  quarterVenues,
} from '../language-quarter';
import {
  FOLK_ATTEND_RADIUS,
  FOLK_GREET_COOLDOWN,
  FOLK_GREET_RADIUS,
  FOLK_GREET_SPACING,
  KEEPER_ROUND_RADIUS,
  QUARTER_FOLK,
  QUARTER_RESIDENTS,
  audienceLevel,
  createFolk,
  folkHoldsSeat,
  folkMeeting,
  isResident,
  type Folk,
} from '../quarter-folk';
import { SceneInteractions, type SceneTarget } from '../scene-interactions';
import { createSimulation, stepSimulation, type Simulation } from '../simulation';
import type { Point, WorldDefinition } from '../types';

const nav = compileNavigation(WORLD);
const slots = compilePoseSlots(WORLD);
const STILL = { x: 0, y: 0 };
const STEP = 1 / 30;
const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
/** Every cell a person stands on to open a house of the quarter. */
const doors = quarterVenues().map(venue => frontOf(QUARTER_STOREFRONTS[venue]));
const sameCell = (a: Point, b: Point) =>
  Math.floor(a.x) === Math.floor(b.x) && Math.floor(a.y) === Math.floor(b.y);
/** How far a point stands from a house's ground: zero inside it. */
function fromFootprint(at: Point, house: { x: number; y: number; width: number; depth: number }) {
  const dx = Math.max(house.x - at.x, 0, at.x - (house.x + house.width));
  const dy = Math.max(house.y - at.y, 0, at.y - (house.y + house.depth));
  return Math.hypot(dx, dy);
}

function member(sim: Simulation, id: string): Folk {
  const found = sim.folk.find(person => person.id === id);
  if (!found) throw new Error('nobody called ' + id);
  return found;
}
/** Sets the person down somewhere, standing still. */
function standAt(sim: Simulation, at: Point): void {
  sim.player.position = { ...at };
  sim.player.path = [];
  sim.player.pose = null;
}
function run(sim: Simulation, seconds: number): void {
  for (let elapsed = 0; elapsed < seconds; elapsed += STEP) stepSimulation(sim, STEP, STILL);
}
/** Where a keeper stands at its door, as its post declares it. */
function doorOf(id: string): Point {
  const spec = QUARTER_FOLK.find(person => person.id === id);
  if (spec?.post.kind !== 'round') throw new Error(id + ' walks a round about its shop');
  return spec.post.door;
}
/**
 * Lives the scene on until the keeper has just come back to its door from its round: its whole
 * while there is still ahead of it.
 */
function untilAtDoor(sim: Simulation, id: string): Folk {
  const keeper = member(sim, id),
    door = doorOf(id);
  const there = () => !keeper.walking && distance(keeper.position, door) < 1e-6;
  for (let elapsed = 0; elapsed < 600 && there(); elapsed += STEP) stepSimulation(sim, STEP, STILL);
  for (let elapsed = 0; elapsed < 600 && !there(); elapsed += STEP)
    stepSimulation(sim, STEP, STILL);
  if (!there()) throw new Error(id + ' never came back to its door');
  return keeper;
}
/** The people of a quarter far from everybody: the person stands at the World's other end. */
function quietQuarter(seed = 1): Simulation {
  const sim = createSimulation(WORLD, seed);
  standAt(sim, WORLD.spawn);
  return sim;
}

describe('the people of the language quarter', () => {
  it('casts one keeper per venue and the eight residents, under the cast ids of the server', () => {
    const ids = QUARTER_FOLK.map(person => person.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect([...ids].sort()).toEqual(
      [
        ...quarterVenues().map(venue => 'keeper.' + venue),
        ...QUARTER_RESIDENTS.map(role => 'resident.' + role),
      ].sort()
    );
    expect(QUARTER_RESIDENTS).toHaveLength(8);
  });

  it('stands every keeper beside its own door, on the street, never where a person opens one', () => {
    for (const venue of quarterVenues()) {
      const at = doorOf('keeper.' + venue);
      expect(isWalkable(nav, at), venue).toBe(true);
      // At its own house, a step out from it: the street side, or behind the market's counter.
      expect(fromFootprint(at, QUARTER_STOREFRONTS[venue]), venue).toBeLessThanOrEqual(1);
      for (const door of doors) expect(sameCell(at, door), venue).toBe(false);
    }
  });

  it('walks every keeper a little about its own house, never far, and back to its door', () => {
    const keepers = createFolk(WORLD, nav, 1).filter(person => !isResident(person.id));
    expect(keepers).toHaveLength(quarterVenues().length);
    for (const keeper of keepers) {
      const door = doorOf(keeper.id),
        route = keeper.route;
      if (!route) throw new Error(keeper.id + ' walks a round');
      // From its door round its stops and back to it, on ground the World can walk.
      expect(distance(route.points[0], door), keeper.id).toBeLessThan(1e-6);
      expect(distance(route.points.at(-1)!, door), keeper.id).toBeLessThan(1e-6);
      expect(route.legs.length, keeper.id).toBeGreaterThanOrEqual(3);
      for (const point of route.points) {
        expect(isWalkable(nav, point), keeper.id).toBe(true);
        expect(distance(point, door), keeper.id).toBeLessThanOrEqual(KEEPER_ROUND_RADIUS);
      }
      // It lingers at every stop, longest at its door, turned to the street.
      expect(route.legs[0].linger, keeper.id).toBe(Math.max(...route.legs.map(leg => leg.linger)));
      expect(route.legs[0].faces, keeper.id).not.toBeNull();
      // Never where a person stands to open a house, its own or another's.
      for (const leg of route.legs)
        for (const door of doors) expect(sameCell(leg.points[0], door), keeper.id).toBe(false);
    }
  });

  it('brings every keeper back to its door from time to time, and takes it away again', () => {
    const sim = quietQuarter(3);
    const keepers = sim.folk.filter(person => !isResident(person.id));
    const atDoor = new Map(keepers.map(keeper => [keeper.id, 0]));
    const away = new Map(keepers.map(keeper => [keeper.id, 0]));
    let samples = 0;
    for (let elapsed = 0; elapsed < 180; elapsed += STEP * 6) {
      run(sim, STEP * 6);
      samples++;
      for (const keeper of keepers) {
        const there = distance(keeper.position, doorOf(keeper.id)) < 1e-6;
        const tally = there ? atDoor : away;
        tally.set(keeper.id, tally.get(keeper.id)! + 1);
      }
    }
    for (const keeper of keepers) {
      // At its door a good share of the time, away about its shop the rest.
      expect(atDoor.get(keeper.id)! / samples, keeper.id).toBeGreaterThan(0.2);
      expect(away.get(keeper.id)! / samples, keeper.id).toBeGreaterThan(0.2);
    }
  });

  it("lets a keeper's hands leave its counter while it walks, back to work at a stop", () => {
    const sim = quietQuarter(5);
    const tending = sim.folk.filter(person => person.work === 'tend' && !isResident(person.id));
    expect(tending.length).toBeGreaterThan(8);
    let walked = 0,
      worked = 0;
    for (let elapsed = 0; elapsed < 120; elapsed += STEP * 3) {
      run(sim, STEP * 3);
      for (const keeper of tending) {
        if (keeper.walking) {
          walked++;
          expect(keeper.gesture, keeper.id).toBeUndefined();
        } else if (keeper.gesture?.kind === 'tend') worked++;
      }
    }
    expect(walked).toBeGreaterThan(0);
    expect(worked).toBeGreaterThan(0);
  });

  it("keeps everyone who stays put, and every keeper's door, inside the quarter and apart", () => {
    const posts = createFolk(WORLD, nav, 1).flatMap(person =>
      person.route === null
        ? [{ id: person.id, at: person.position }]
        : isResident(person.id)
          ? []
          : [{ id: person.id, at: doorOf(person.id) }]
    );
    expect(posts.length).toBeGreaterThan(20);
    for (const { id, at } of posts) {
      expect(at.x, id).toBeGreaterThanOrEqual(LANGUAGE_ZONE.x);
      expect(at.y, id).toBeGreaterThanOrEqual(LANGUAGE_ZONE.y);
      expect(at.x, id).toBeLessThan(LANGUAGE_ZONE.x + LANGUAGE_ZONE.width);
      expect(at.y, id).toBeLessThan(LANGUAGE_ZONE.y + LANGUAGE_ZONE.height);
      for (const other of posts)
        if (other.id !== id)
          expect(distance(at, other.at), id + '/' + other.id).toBeGreaterThan(1.1);
    }
  });

  it('seats the residents who sit on seats of the World, one each', () => {
    const seats = QUARTER_FOLK.flatMap(person =>
      person.post.kind === 'seat' ? [person.post.slot] : []
    );
    expect(seats.length).toBeGreaterThanOrEqual(2);
    expect(new Set(seats).size).toBe(seats.length);
    for (const seat of seats)
      expect(
        slots.some(slot => slot.id === seat),
        seat
      ).toBe(true);
  });

  it('walks its strollers round routes the World can walk, back to where they set out', () => {
    const strollers = createFolk(WORLD, nav, 1).filter(
      person => person.route !== null && isResident(person.id)
    );
    expect(strollers.map(person => person.id).sort()).toEqual(
      ['resident.dog_walker', 'resident.neighbour', 'resident.tourist'].sort()
    );
    for (const person of strollers) {
      const route = person.route!;
      expect(route.length, person.id).toBeGreaterThan(8);
      for (const point of route.points) expect(isWalkable(nav, point), person.id).toBe(true);
      expect(distance(route.points[0], route.points.at(-1)!), person.id).toBeLessThan(1e-6);
    }
  });

  it('lives the same moment the same way, and moves on as its own clock runs', () => {
    const one = quietQuarter(7),
      two = quietQuarter(7);
    run(one, 12);
    run(two, 12);
    expect(one.folk.map(person => person.position)).toEqual(
      two.folk.map(person => person.position)
    );
    const walker = member(one, 'resident.dog_walker');
    const before = { ...walker.position };
    run(one, 3);
    expect(distance(before, walker.position)).toBeGreaterThan(0.5);
  });

  it('holds nobody in a World without a quarter', () => {
    const plain: WorldDefinition = { ...WORLD, zones: [], props: [], grounds: [] };
    expect(createFolk(plain, compileNavigation(plain), 1)).toEqual([]);
  });
});

describe('a character of the quarter meeting the person', () => {
  const door = doorOf('keeper.cafe');
  const beside = { x: door.x + 1.4, y: door.y + 0.4 };

  it('plays to an audience: the musician strums for whoever listens, and only tunes otherwise', () => {
    const sim = quietQuarter();
    const musician = member(sim, 'resident.musician');
    const playing = (seconds: number) => {
      let strums = 0,
        samples = 0;
      for (let elapsed = 0; elapsed < seconds; elapsed += STEP * 3) {
        run(sim, STEP * 3);
        samples++;
        if (musician.gesture?.kind === 'strum') strums++;
      }
      return strums / samples;
    };
    // Nobody within earshot: a tuning now and then, never a concert.
    const alone = playing(30);
    expect(alone).toBeGreaterThan(0);
    expect(alone).toBeLessThan(0.2);
    // Someone listening from across the square, too far to be greeted: he plays, and keeps on.
    standAt(sim, { x: musician.position.x - 5, y: musician.position.y });
    expect(playing(10)).toBe(1);
  });

  it('is heard whole near the musician, fading with distance, not at all out of earshot', () => {
    expect(audienceLevel(0)).toBe(1);
    expect(audienceLevel(2)).toBe(1);
    expect(audienceLevel(5)).toBeGreaterThan(0);
    expect(audienceLevel(5)).toBeLessThan(1);
    expect(audienceLevel(7)).toBe(0);
    expect(audienceLevel(40)).toBe(0);
    for (let d = 0; d < 8; d += 0.25)
      expect(audienceLevel(d + 0.25)).toBeLessThanOrEqual(audienceLevel(d));
    // In the scene: nobody hears him from afar; coming closer, louder.
    const sim = quietQuarter();
    const musician = member(sim, 'resident.musician');
    run(sim, STEP);
    expect(sim.audience).toBe(0);
    standAt(sim, { x: musician.position.x - 5, y: musician.position.y });
    run(sim, STEP);
    const across = sim.audience;
    expect(across).toBeGreaterThan(0);
    standAt(sim, { x: musician.position.x - 1.5, y: musician.position.y });
    run(sim, STEP);
    expect(sim.audience).toBeGreaterThan(across);
  });

  it('lets the tourist read her map upside down now and then, and nobody else', () => {
    const sim = quietQuarter();
    const tourist = member(sim, 'resident.tourist');
    let upside = 0,
      upright = 0;
    for (let elapsed = 0; elapsed < 60; elapsed += STEP * 3) {
      run(sim, STEP * 3);
      for (const person of sim.folk) {
        const gesture = person.gesture;
        if (gesture?.kind !== 'hold') continue;
        if (gesture.phase === 1) {
          expect(person.id).toBe('resident.tourist');
          upside++;
        } else if (person === tourist) upright++;
      }
    }
    expect(upside).toBeGreaterThan(0);
    expect(upright).toBeGreaterThan(upside);
  });

  it('lets the student type on the laptop on her knees, and nothing else', () => {
    const sim = quietQuarter();
    const student = member(sim, 'resident.student');
    const kinds = new Set<string | undefined>();
    for (let elapsed = 0; elapsed < 30; elapsed += STEP * 3) {
      run(sim, STEP * 3);
      expect(student.pose?.kind).toBe('sit');
      kinds.add(student.gesture?.kind);
    }
    expect([...kinds].sort()).toEqual(['type', undefined]);
  });

  it('greets the person who comes near, once, turned toward them', () => {
    const sim = quietQuarter();
    untilAtDoor(sim, 'keeper.cafe');
    standAt(sim, beside);
    stepSimulation(sim, STEP, STILL);
    expect(sim.folkGreeting).toBe('keeper.cafe');
    sim.folkGreeting = null;
    const keeper = member(sim, 'keeper.cafe');
    // East and a little south of her: the heading between south-east (1) and east (0).
    expect([0, 1]).toContain(keeper.heading);
    expect(keeper.gesture?.kind).toBe('wave');
    run(sim, 4);
    expect(sim.folkGreeting).toBeNull();
    expect([0, 1]).toContain(keeper.heading);
  });

  it('greets again only once the person has been away a while', () => {
    const sim = quietQuarter();
    const keeper = untilAtDoor(sim, 'keeper.cafe');
    const near = () => ({ x: keeper.position.x + 1.4, y: keeper.position.y + 0.4 });
    standAt(sim, near());
    run(sim, 0.5);
    expect(sim.folkGreeting).toBe('keeper.cafe');
    sim.folkGreeting = null;
    standAt(sim, WORLD.spawn);
    run(sim, 2);
    standAt(sim, near());
    run(sim, 0.5);
    expect(sim.folkGreeting).toBeNull();
    standAt(sim, WORLD.spawn);
    run(sim, FOLK_GREET_COOLDOWN);
    // Wherever her round has taken her meanwhile.
    standAt(sim, near());
    run(sim, 0.5);
    expect(sim.folkGreeting).toBe('keeper.cafe');
  });

  it('lets one character speak at a time', () => {
    const sim = quietQuarter();
    const barista = untilAtDoor(sim, 'keeper.cafe').position;
    const student = member(sim, 'resident.student').position;
    // Between the café's keeper and the student at its terrace, near both.
    const between = { x: (barista.x + student.x) / 2, y: (barista.y + student.y) / 2 };
    expect(distance(between, barista)).toBeLessThanOrEqual(FOLK_GREET_RADIUS);
    expect(distance(between, student)).toBeLessThanOrEqual(FOLK_GREET_RADIUS);
    standAt(sim, between);
    const heard: string[] = [];
    for (let elapsed = 0; elapsed < FOLK_GREET_SPACING * 0.9; elapsed += STEP) {
      stepSimulation(sim, STEP, STILL);
      if (sim.folkGreeting) heard.push(sim.folkGreeting);
      sim.folkGreeting = null;
    }
    expect(heard).toHaveLength(1);
    run(sim, FOLK_GREET_SPACING);
    expect(sim.folkGreeting).not.toBeNull();
  });

  it('greets nobody while a private panel holds the scene', () => {
    const sim = quietQuarter();
    untilAtDoor(sim, 'keeper.cafe');
    sim.greetingsHeld = true;
    standAt(sim, beside);
    run(sim, 2);
    expect(sim.folkGreeting).toBeNull();
    sim.greetingsHeld = false;
    run(sim, 0.2);
    expect(sim.folkGreeting).toBe('keeper.cafe');
  });

  it('stops a walker on its round while it attends to the person, then walks on', () => {
    const sim = quietQuarter();
    run(sim, 5);
    const walker = member(sim, 'resident.dog_walker');
    standAt(sim, { x: walker.position.x + 0.6, y: walker.position.y + 0.6 });
    run(sim, 0.2);
    expect(walker.walking).toBe(false);
    const held = { ...walker.position };
    run(sim, 3);
    expect(walker.position).toEqual(held);
    expect(distance(sim.player.position, walker.position)).toBeLessThan(FOLK_ATTEND_RADIUS);
    standAt(sim, WORLD.spawn);
    run(sim, 2);
    expect(walker.walking).toBe(true);
    expect(distance(walker.position, held)).toBeGreaterThan(0.5);
  });

  it('gives up its seat to whoever sits there, standing beside it', () => {
    const sim = quietQuarter();
    const spec = QUARTER_FOLK.find(person => person.id === 'resident.retiree')!;
    if (spec.post.kind !== 'seat') throw new Error('the retiree sits on the bench');
    const seat = slots.find(slot => slot.id === (spec.post.kind === 'seat' && spec.post.slot))!;
    run(sim, 0.1);
    const retiree = member(sim, 'resident.retiree');
    expect(retiree.pose?.id).toBe(seat.id);
    expect(retiree.position).toEqual(seat.position);
    sim.player.position = { ...seat.position };
    sim.player.pose = seat;
    run(sim, 0.1);
    expect(retiree.pose).toBeNull();
    expect(retiree.position).toEqual(seat.approach);
  });

  it('never offers the person a seat a character sits on', () => {
    const sim = quietQuarter();
    run(sim, 0.1);
    const spec = QUARTER_FOLK.find(person => person.id === 'resident.retiree')!;
    const held = spec.post.kind === 'seat' ? spec.post.slot : '';
    const seat = slots.find(slot => slot.id === held)!;
    expect(folkHoldsSeat(sim, held)).toBe(true);
    // The person stands right before the character's seat: the nearest of the bench.
    standAt(sim, seat.approach);
    const interactions = new SceneInteractions(sim, { canOpen: () => true, open: () => true });
    const chosen = interactions.resolve({ kind: 'object', id: seat.prop });
    expect(chosen.kind).toBe('pose');
    expect(chosen.kind === 'pose' && chosen.id).not.toBe(held);
  });
});

describe('a conversation with a resident of the square', () => {
  /** A host that opens only conversations with the quarter's people, and records them. */
  function host() {
    const opened: SceneTarget[] = [];
    return {
      opened,
      canOpen: (target: SceneTarget) => target.kind === 'folk',
      open: (target: SceneTarget) => {
        opened.push(target);
        return true;
      },
    };
  }

  it('walks the person up to them, even to the bench they sit on, and opens it there', () => {
    const sim = quietQuarter();
    run(sim, 0.1);
    const scene = host();
    const interactions = new SceneInteractions(sim, scene);
    // From across the fountain to the retiree on her bench.
    standAt(sim, { x: 115.5, y: 69.5 });
    expect(interactions.choose({ kind: 'folk', id: 'resident.retiree' })).toBe(true);
    for (let i = 0; i < 900 && !scene.opened.length; i++) {
      stepSimulation(sim, STEP, STILL);
      interactions.update();
    }
    expect(scene.opened).toEqual([{ kind: 'folk', id: 'resident.retiree' }]);
    expect(distance(sim.player.position, member(sim, 'resident.retiree').position)).toBeLessThan(
      FOLK_ATTEND_RADIUS
    );
  });

  it('offers the resident beside the person as the thing to do', () => {
    const sim = quietQuarter();
    run(sim, 0.1);
    const interactions = new SceneInteractions(sim, host());
    const painter = member(sim, 'resident.painter');
    standAt(sim, { x: painter.position.x + 1, y: painter.position.y });
    expect(interactions.nearest()).toEqual({ kind: 'folk', id: 'resident.painter' });
  });

  it('can be met by the person, wherever each resident stands or sits', () => {
    const sim = quietQuarter();
    run(sim, 0.1);
    for (const person of sim.folk.filter(folk => isResident(folk.id))) {
      const meeting = folkMeeting(person);
      // A point the person's body fits on: a route to it exists, if only of one step.
      expect(findRoute(nav, meeting, meeting).length, person.id).toBeGreaterThan(0);
    }
  });

  it('lets the chess player ponder his move chin in hand, never reaching over his board', () => {
    const sim = quietQuarter();
    const player = member(sim, 'resident.chess_player');
    const kinds = new Set<string | undefined>();
    for (let elapsed = 0; elapsed < 40; elapsed += STEP * 3) {
      run(sim, STEP * 3);
      kinds.add(player.gesture?.kind);
    }
    expect([...kinds].sort()).toEqual(['chin', undefined]);
  });

  it('seats the chess player in the bandstand, met from its steps where the camera sees them', () => {
    const sim = quietQuarter();
    run(sim, 0.1);
    const player = member(sim, 'resident.chess_player');
    const bandstand = WORLD.props.find(prop => prop.key === 'quarter-bandstand');
    if (!bandstand) throw new Error('the quarter has its bandstand');
    // He plays on its floor, at the board in its middle, seated above the ground; his shadow falls
    // on that floor, not on the grass beneath it.
    expect(fromFootprint(player.position, bandstand)).toBe(0);
    expect(player.pose?.prop).toBe(bandstand.id);
    expect(player.pose?.floor).toBe(BANDSTAND_FLOOR);
    expect(player.pose?.elevation).toBeGreaterThan(BANDSTAND_FLOOR);
    // He sits behind his board facing the camera: up the stage from it, turned to the camera,
    // the board straight before him on the screen and his face in sight.
    const middle = { x: bandstand.x + bandstand.width / 2, y: bandstand.y + bandstand.depth / 2 };
    expect(player.position.x).toBeLessThan(middle.x);
    expect(player.position.y).toBeLessThan(middle.y);
    expect(middle.x - player.position.x).toBeCloseTo(middle.y - player.position.y, 6);
    expect(player.heading).toBe(1);
    // The roof clears his head as the camera sees it: his crown well under the front of the
    // eaves on the screen, never the roof sitting on it (owner's review, 20 Nov).
    const crown = project(player.position, HEAD_TOP + (player.pose?.elevation ?? 0) - 0.53).y;
    const r = bandstandRadius(bandstand);
    const eaves = Math.max(
      ...[Math.PI / 8, (3 * Math.PI) / 8].map(
        angle =>
          project(
            { x: middle.x + r * Math.cos(angle), y: middle.y + r * Math.sin(angle) },
            bandstandEaves(bandstand)
          ).y
      )
    );
    expect(crown - eaves).toBeGreaterThan(12);
    // He is met in front of it, on the camera's side, where a person can stand.
    const meeting = folkMeeting(player);
    expect(isWalkable(nav, meeting)).toBe(true);
    expect(meeting.y).toBeGreaterThan(bandstand.y + bandstand.depth);
    expect(distance(meeting, player.position)).toBeLessThan(5.5);
  });
});
