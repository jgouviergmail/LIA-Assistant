import { expect, it } from 'vitest';
import { WORLD } from '../definition';
import { sortProps } from '../prop-sort';
import type { WorldProp } from '../types';

it('keeps every foreground wall segment in front of the long bottle shelf', () => {
  const shelf = WORLD.props.find(p => p.kind === 'bottles')!;
  const walls = WORLD.props.filter(
    p =>
      p.kind === 'partition' &&
      p.x >= shelf.x + shelf.width &&
      p.x < shelf.x + shelf.width + 1 &&
      p.y >= shelf.y &&
      p.y < shelf.y + shelf.depth
  );
  expect(walls).toHaveLength(6);
  const sorted = sortProps(WORLD.props);
  for (const wall of walls) expect(sorted.indexOf(wall)).toBeGreaterThan(sorted.indexOf(shelf));
});

it.each(['x', 'y'] as const)('orders long furniture between walls on the %s axis', axis => {
  const furniture: WorldProp = {
    ...WORLD.props.find(p => p.kind === 'bottles')!,
    x: 1,
    y: 1,
    width: axis === 'x' ? 0.35 : 6,
    depth: axis === 'x' ? 6 : 0.35,
  };
  const walls = Array.from({ length: 6 }, (_, i) =>
    [0, 2].map(offset => ({
      ...WORLD.props.find(p => p.kind === 'partition')!,
      id: `wall:${offset}:${i}`,
      x: axis === 'x' ? offset : 1 + i,
      y: axis === 'y' ? offset : 1 + i,
    }))
  ).flat();
  const sorted = sortProps([furniture, ...walls].reverse());
  for (const wall of walls) {
    if (wall[axis] === 0) expect(sorted.indexOf(wall)).toBeLessThan(sorted.indexOf(furniture));
    else expect(sorted.indexOf(wall)).toBeGreaterThan(sorted.indexOf(furniture));
  }
});
it('paints mounted decorations after their support without changing identities or collisions', () => {
  const sorted = sortProps(WORLD.props);
  expect(new Set(sorted.map(p => p.id)).size).toBe(WORLD.props.length);
  const clock = WORLD.props.find(p => p.kind === 'alarm')!;
  expect(clock.support).toBeDefined();
  expect(sorted.indexOf(clock)).toBeGreaterThan(sorted.findIndex(p => p.id === clock.support));
  expect(sorted.find(p => p.id === clock.id)).toBe(clock);
});
it('does not loop on invalid support cycles or discard an orphaned decoration', () => {
  const first = WORLD.props[0],
    second = WORLD.props[1];
  const props = [
    { ...first, support: second.id },
    { ...second, support: first.id },
    { ...WORLD.props[2], support: 'missing' },
  ];
  expect(sortProps(props)).toHaveLength(3);
});

it('draws a festoon after everything it passes in front of, wherever its near end is', () => {
  const sorted = sortProps(WORLD.props);
  const festoons = WORLD.props.filter(p => p.kind === 'garland');
  const terrace = WORLD.zones.find(zone => zone.id === 'terrace')!;
  const edge = terrace.y + terrace.height;
  // The planters and the chairs of the last row of the deck, against the lawn.
  const along = WORLD.props.filter(
    p =>
      (p.kind === 'planter' || p.kind === 'chair') &&
      p.y + p.depth === edge &&
      p.x >= terrace.x &&
      p.x < terrace.x + terrace.width
  );
  expect(festoons).toHaveLength(4);
  expect(along.length).toBeGreaterThanOrEqual(5);
  let tied = 0;
  for (const garland of festoons)
    for (const prop of along) {
      // Disjoint on screen: nothing to order.
      if (
        prop.x - prop.y - prop.depth >= garland.x - garland.y + garland.width ||
        garland.x - garland.y - garland.depth >= prop.x - prop.y + prop.width
      )
        continue;
      tied++;
      expect(sorted.indexOf(garland), `${garland.id} over ${prop.id}`).toBeGreaterThan(
        sorted.indexOf(prop)
      );
    }
  // Each planter is passed by two spans: before, the first one was drawn under it.
  expect(tied).toBeGreaterThanOrEqual(6);
});

it('ties to a span only what it can meet on screen, on its own side', () => {
  const garland: WorldProp = {
    ...WORLD.props.find(p => p.kind === 'garland')!,
    id: 'span',
    x: 0,
    y: 10,
    width: 12,
    depth: 0.3,
    height: 2.8,
  };
  const box = (id: string, x: number, y: number, height = 1): WorldProp => ({
    ...WORLD.props.find(p => p.kind === 'planter')!,
    id,
    x,
    y,
    width: 1,
    depth: 1,
    height,
    support: undefined,
  });
  // Just behind its near end, just in front of its far end, and far behind it.
  const behindIt = box('behind', 11.5, 9),
    inFront = box('front', 1, 10.6),
    away = box('away', 4, 2);
  const sorted = sortProps([inFront, garland, behindIt, away]);
  const at = (prop: WorldProp) => sorted.indexOf(prop);
  expect(sorted).toHaveLength(4);
  // The depth key alone would draw the box in front first, and the one behind last.
  expect(at(behindIt)).toBeLessThan(at(garland));
  expect(at(garland)).toBeLessThan(at(inFront));
  // What the span cannot reach keeps the place its own depth gives it.
  expect(at(away)).toBe(0);
});
