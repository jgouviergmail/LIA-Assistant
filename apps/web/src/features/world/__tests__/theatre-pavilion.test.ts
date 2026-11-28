import { expect, it } from 'vitest';
import { WORLD, groundAt } from '../definition';
import { compileNavigation, findRoute, moveActor } from '../navigation';
import { objectApproaches } from '../scene-interactions';
import { authoredActivity } from '../activity-catalogue';
import { LANGUAGE_ZONE } from '../language-quarter';

it('connects the Theatre and the quarter to the terrace with shoulder clearance', () => {
  const theatre = WORLD.zones.find(zone => zone.id === 'theatre');
  expect(theatre).toBeDefined();
  // The World grew east for the language quarter (ADR-396).
  expect(WORLD.width).toBe(128);
  expect(WORLD.height).toBe(84);
  const nav = compileNavigation(WORLD);
  // From the terrace: east along the walk to the lane, down it to the forecourt, in by the door;
  // and north along the house to the quarter's gate, under it into the grand-rue.
  const toTheatre = [
    { x: 65.5, y: 52.5 },
    { x: 91, y: 52.5 },
    { x: 91, y: 70.5 },
    theatre!.arrival,
  ];
  const toGate = [
    { x: 65.5, y: 52.5 },
    { x: 72, y: 52.5 },
    { x: 72, y: 31.5 },
    LANGUAGE_ZONE.arrival,
  ];
  for (const targets of [toTheatre, toTheatre.toReversed(), toGate, toGate.toReversed()]) {
    let position = targets[0];
    for (const target of targets.slice(1)) {
      const steps = Math.ceil(Math.hypot(target.x - position.x, target.y - position.y) / 0.1);
      const delta = { x: (target.x - position.x) / steps, y: (target.y - position.y) / steps };
      for (let i = 0; i < steps; i++) position = moveActor(nav, position, delta);
      expect(position.x).toBeCloseTo(target.x);
      expect(position.y).toBeCloseTo(target.y);
    }
  }
  expect(groundAt(WORLD, 72, 51)).toBe('path');
  for (const zone of WORLD.zones) {
    expect(findRoute(nav, WORLD.spawn, zone.arrival), zone.id).not.toHaveLength(0);
    expect(findRoute(nav, zone.arrival, WORLD.spawn), zone.id).not.toHaveLength(0);
  }
});

it('offers a static rehearsal stage, reflection bench and sign without any personal scene', () => {
  const nav = compileNavigation(WORLD);
  for (const key of ['theatre-stage', 'theatre-coach', 'theatre-sign']) {
    const prop = WORLD.props.find(item => item.key === key);
    expect(prop, key).toBeDefined();
    if (!prop) throw Error('Missing Theatre cue');
    expect(authoredActivity(prop.activity)).toEqual({ kind: 'workspace', id: 'theatre' });
    expect(
      objectApproaches(prop, WORLD.spawn).some(to => findRoute(nav, WORLD.spawn, to).length > 0)
    ).toBe(true);
  }
  expect(
    WORLD.props.some(prop => prop.kind === 'tree' && prop.x === 71 && [48, 56].includes(prop.y))
  ).toBe(false);
});
