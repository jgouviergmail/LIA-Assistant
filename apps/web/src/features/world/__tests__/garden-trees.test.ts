import { describe, expect, it } from 'vitest';
import { WORLD, groundAt, SITE_OFFSET_X } from '../definition';
import { HOUSE_GARDEN } from '../house-garden';
import { POND } from '../house-layout';
import { GARDEN_TREES } from '../garden-planting';
import { compileNavigation } from '../navigation';
import { isSheltered } from '../shelter';
import { TREE_FOOTPRINT, plantTree, treeStature, treeStyleOf } from '../tree-catalogue';
import { propTextureKey } from '../art/prop-style';
import { propBounds, propFrame } from '../art/prop-frame';

const trees = WORLD.props.filter(prop => prop.kind === 'tree');

describe('authored garden trees', () => {
  it('uses all eight explicit families and shares bounded texture identities', () => {
    const garden = HOUSE_GARDEN.filter(prop => prop.kind === 'tree');
    expect(new Set(garden.map(tree => treeStyleOf(tree).species)).size).toBe(8);
    expect(new Set(garden.map(tree => treeStyleOf(tree).maturity)).size).toBe(3);
    expect(trees.every(tree => tree.tree !== undefined)).toBe(true);
    // A finite family of sprites, far smaller than the number of trees that reuse them.
    const textures = new Set(trees.map(tree => propTextureKey(tree, false, false)));
    expect(textures.size).toBeLessThanOrEqual(8 * 3 * 2);
    expect(textures.size).toBeLessThan(trees.length / 3);
  });

  it('roots every trunk in one walkable cell of turf, whatever its crown', () => {
    const navigation = compileNavigation({ ...WORLD, props: [] });
    for (const tree of trees) {
      const cells = new Set<string>();
      for (let y = Math.floor(tree.y); y < Math.ceil(tree.y + tree.depth); y++)
        for (let x = Math.floor(tree.x); x < Math.ceil(tree.x + tree.width); x++)
          cells.add(x + ':' + y);
      expect(cells.size, tree.id).toBe(1);
      const [x, y] = [...cells][0].split(':').map(Number);
      expect(groundAt(WORLD, x, y), tree.id).toBe('grass');
      expect(navigation.blocked[y * WORLD.width + x], tree.id).toBe(0);
      expect(isSheltered(WORLD, { x: x + 0.5, y: y + 0.5 }), tree.id).toBe(false);
      expect(tree.width).toBe(TREE_FOOTPRINT);
    }
    expect(new Set(trees.map(tree => tree.id)).size).toBe(trees.length);
  });

  it('allocates each crown from the one stature its painter and its shade use', () => {
    for (const tree of trees) {
      const stature = treeStature(treeStyleOf(tree));
      const frame = propFrame(tree),
        bounds = propBounds(tree);
      expect(tree.height, tree.id).toBe(stature.height);
      // The crown, a little leaf fuzz included, fits on both sides and above the collar.
      expect(frame.width / 2, tree.id).toBeGreaterThanOrEqual(stature.wide + 6);
      expect(frame.anchorY + ((tree.width + tree.depth) / 2) * 16, tree.id).toBeGreaterThanOrEqual(
        stature.tall + 6
      );
      expect(bounds.width).toBe(frame.width);
    }
    const young = plantTree(10.5, 10.5, 'broadleaf', 'young'),
      grand = plantTree(10.5, 10.5, 'broadleaf', 'grand');
    expect(propFrame(grand).width).toBeGreaterThan(propFrame(young).width * 1.6);
    expect(grand.width).toBe(young.width);
  });
});

it('composes groves and clearings instead of an even sprinkle', () => {
  const near = (tree: (typeof trees)[number], radius: number) =>
    trees.filter(other => other !== tree && Math.hypot(tree.x - other.x, tree.y - other.y) < radius)
      .length;
  // Many trees stand in company; a few specimens stand alone.
  expect(trees.filter(tree => near(tree, 4.5) >= 3).length).toBeGreaterThan(30);
  expect(trees.filter(tree => near(tree, 4.5) === 0).length).toBeGreaterThan(2);
  // The orchard is one family; the stand beyond the oak is all birch (the meadow south-east of
  // the town, in house coordinates).
  const within = (x: number, y: number, radius: number) =>
    GARDEN_TREES.filter(([tx, ty]) => Math.hypot(tx - x, ty - y) < radius);
  expect(within(95, 69, 7).every(([, , species]) => species === 'flowering')).toBe(true);
  expect(within(95, 69, 7).length).toBeGreaterThanOrEqual(8);
  expect(within(114, 77, 4).every(([, , species]) => species === 'birch')).toBe(true);
  expect(within(114, 77, 4).length).toBe(5);
});

it('keeps the willow leaning over the pond and the view of the water open', () => {
  const willow = GARDEN_TREES.find(
    ([, , species, maturity]) => species === 'willow' && maturity === 'grand'
  );
  expect(willow).toBeDefined();
  const [x, y] = willow!;
  expect(x).toBeLessThan(POND.x);
  expect(Math.hypot(x - POND.x, y - POND.y)).toBeLessThan(3);
  // Nothing tall stands on the near side of the water or of its two seats.
  expect(
    GARDEN_TREES.filter(
      ([tx, ty]) => tx > POND.x && tx < POND.x + POND.width + 2 && ty > POND.y + POND.height
    ).filter(([, ty]) => ty < 81)
  ).toEqual([]);
});

it('stands tall crowns behind the walks: their near sides stay low', () => {
  // The main walk runs along x 30..33 in house coordinates; its near side is the east.
  const nearMainWalk = GARDEN_TREES.filter(([x, y]) => x >= 33 && x < 36 && y >= 55 && y <= 76);
  expect(nearMainWalk).toEqual([]);
  // The studio walk runs along y 76..79; nothing mature rises within its first near row.
  const nearStudioWalk = GARDEN_TREES.filter(([x, y]) => x >= 32 && x <= 56 && y >= 79 && y < 81);
  expect(nearStudioWalk).toEqual([]);
  // And no trunk at all on a walk, the terrace or the forecourt.
  for (const tree of trees)
    expect(
      ['path', 'deck'].includes(groundAt(WORLD, Math.floor(tree.x), Math.floor(tree.y))),
      tree.id
    ).toBe(false);
  expect(SITE_OFFSET_X).toBeGreaterThan(0);
});
