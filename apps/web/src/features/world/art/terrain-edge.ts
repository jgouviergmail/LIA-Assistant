import { groundAt } from '../definition';
import { project } from '../geometry';
import type { Point, WorldDefinition } from '../types';
import { leafNoise } from './tree-canopy';

const EDGES = [
  { dx: 0, dy: -1, a: { x: 0, y: 0 }, b: { x: 1, y: 0 }, inward: { x: 0, y: 1 } },
  { dx: 1, dy: 0, a: { x: 1, y: 0 }, b: { x: 1, y: 1 }, inward: { x: -1, y: 0 } },
  { dx: 0, dy: 1, a: { x: 0, y: 1 }, b: { x: 1, y: 1 }, inward: { x: 0, y: -1 } },
  { dx: -1, dy: 0, a: { x: 0, y: 0 }, b: { x: 0, y: 1 }, inward: { x: 1, y: 0 } },
] as const;

/**
 * Where a walk meets the lawn, turf creeps over the stone in uneven tufts. Baked into the
 * path cell, never an extra live layer; nothing is drawn beyond the cell's own diamond.
 */
export function paintPathVerge(
  c: CanvasRenderingContext2D,
  world: WorldDefinition,
  x: number,
  y: number,
  origin: Point
): void {
  c.save();
  for (const [index, edge] of EDGES.entries()) {
    const nx = x + edge.dx,
      ny = y + edge.dy;
    if (
      nx < 0 ||
      ny < 0 ||
      nx >= world.width ||
      ny >= world.height ||
      groundAt(world, nx, ny) !== 'grass'
    )
      continue;
    const at = (t: number, depth: number) => {
      const point = project({
        x: edge.a.x + (edge.b.x - edge.a.x) * t + edge.inward.x * depth,
        y: edge.a.y + (edge.b.y - edge.a.y) * t + edge.inward.y * depth,
      });
      return { x: origin.x + point.x, y: origin.y + point.y };
    };
    // A soft shade under the overhanging turf, then the turf itself.
    c.fillStyle = 'rgba(88,84,62,.22)';
    c.beginPath();
    let start = at(0, 0);
    c.moveTo(start.x, start.y);
    for (let step = 1; step <= 6; step++) {
      const point = at(step / 6, 0);
      c.lineTo(point.x, point.y);
    }
    for (let step = 6; step >= 0; step--) {
      const point = at(step / 6, 0.09);
      c.lineTo(point.x, point.y);
    }
    c.closePath();
    c.fill();
    c.fillStyle = '#6ba055';
    c.beginPath();
    start = at(0, 0);
    c.moveTo(start.x, start.y);
    for (let step = 1; step <= 6; step++) {
      const point = at(step / 6, 0);
      c.lineTo(point.x, point.y);
    }
    for (let tuft = 11; tuft >= 0; tuft--) {
      const reach = 0.02 + leafNoise(tuft + index * 13, x * 3 + y * 7) * 0.07;
      const point = at((tuft + 0.5) / 12, tuft % 2 ? reach : reach * 0.35);
      c.lineTo(point.x, point.y);
    }
    c.closePath();
    c.fill();
    c.fillStyle = '#84b062';
    for (let blade = 0; blade < 4; blade++) {
      const point = at(
        (blade + 0.2 + leafNoise(blade, x + y * 5 + index)) / 4.4,
        0.03 + leafNoise(blade + 7, x * 5 + y) * 0.05
      );
      c.fillRect(point.x, point.y, 1.3, 0.7);
    }
  }
  c.restore();
}
