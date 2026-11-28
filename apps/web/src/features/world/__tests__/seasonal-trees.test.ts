import { afterEach, expect, it, vi } from 'vitest';
import { canvasContext } from '@/__tests__/fixtures/canvas-context';
import { HOUSE_GARDEN } from '../house-garden';
import { Painter } from '../art/painter';
import { paintTree } from '../art/trees';
import type { Season } from '../season';
import type { TreeSpecies } from '../types';

afterEach(() => vi.restoreAllMocks());

/** Observe Canvas output, including gradient stops; jsdom does not rasterize it. */
function treeArt(species: TreeSpecies, season: Season) {
  const tree = HOUSE_GARDEN.find(prop => prop.tree?.species === species);
  if (!tree) throw new Error(`Missing ${species}`);
  const geometry: (string | number)[][] = [];
  const colors: string[] = [];
  let fills = 0;
  const command =
    (name: string) =>
    (...values: number[]) =>
      geometry.push([name, ...values]);
  const gradient = () => ({ addColorStop: (_offset: number, color: string) => colors.push(color) });
  const context = canvasContext({
    moveTo: command('move'),
    lineTo: command('line'),
    quadraticCurveTo: command('quadratic'),
    bezierCurveTo: command('bezier'),
    ellipse: (x, y, rx, ry, rotation, start, end, anticlockwise = false) => {
      geometry.push(['ellipse', x, y, rx, ry, rotation, start, end, Number(anticlockwise)]);
    },
    fill: () => {
      fills++;
      if (typeof context.fillStyle === 'string') colors.push(context.fillStyle);
    },
    createLinearGradient: gradient,
    createRadialGradient: gradient,
  });
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context);
  const painter = new Painter(tree.width, tree.depth, tree.height, 1, season);
  paintTree(painter, tree);
  vi.restoreAllMocks();
  expect(geometry.length).toBeGreaterThan(0);
  expect(fills).toBeGreaterThan(0);
  return { fills, colors, geometry };
}

it.each(['broadleaf', 'birch', 'flowering', 'willow', 'maple'] as const)(
  'renders a sparse winter crown for %s',
  species => {
    expect(treeArt(species, 'winter').fills).toBeLessThan(treeArt(species, 'summer').fills);
  }
);
it('retains conifer structure in winter and gives blossoms their spring color', () => {
  const winter = treeArt('conifer', 'winter');
  const summer = treeArt('conifer', 'summer');
  expect(winter.fills).toBe(summer.fills);
  expect(winter.geometry).toEqual(summer.geometry);
  expect(treeArt('flowering', 'spring').colors).not.toEqual(treeArt('flowering', 'summer').colors);
  expect(treeArt('maple', 'autumn').colors).not.toEqual(treeArt('maple', 'summer').colors);
});

it('paints six distinguishable summer silhouettes', () => {
  const signatures = (
    ['broadleaf', 'birch', 'conifer', 'flowering', 'willow', 'maple'] as const
  ).map(species => JSON.stringify(treeArt(species, 'summer').geometry));
  expect(new Set(signatures).size).toBe(6);
});

it.each(['broadleaf', 'birch', 'conifer', 'willow', 'maple'] as const)(
  'gives %s a fresh spring palette without changing its summer structure',
  species => {
    const spring = treeArt(species, 'spring');
    const summer = treeArt(species, 'summer');
    expect(spring.geometry).toEqual(summer.geometry);
    expect(spring.fills).toBe(summer.fills);
    expect(spring.colors).not.toEqual(summer.colors);
  }
);

it('carries blossom in spring, fruit in summer, and nothing but its leaves in autumn', () => {
  const spring = treeArt('flowering', 'spring'),
    summer = treeArt('flowering', 'summer'),
    autumn = treeArt('flowering', 'autumn');
  // Sprays of blossom, then a few fruit, then none: each season lays fewer shapes on the crown.
  expect(spring.fills).toBeGreaterThan(summer.fills);
  expect(summer.fills).toBeGreaterThan(autumn.fills);
  // The other species carry no accent at all: their crown is the same count in both seasons.
  expect(treeArt('broadleaf', 'spring').fills).toBe(treeArt('broadleaf', 'summer').fills);
});
