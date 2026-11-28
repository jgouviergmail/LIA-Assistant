import type { WorldProp } from '../types';
import { paintModel, type ModelPart, type ModelVertex } from './model';
import { Painter } from './painter';
import { roomModel } from './room-models';

interface CatLayer {
  prop: WorldProp;
  alpha: number;
}
function localParts(prop: WorldProp): ModelPart[] {
  return (roomModel(prop) ?? []).map(part => {
    if (part.kind === 'box')
      return { ...part, x: part.x - prop.width / 2, y: part.y - prop.depth / 2 };
    return {
      ...part,
      points: part.points.map(point => ({
        ...point,
        x: point.x - prop.width / 2,
        y: point.y - prop.depth / 2,
      })),
    };
  });
}
/** One interpolated body, head, pair of eyes and set of limbs, centered at the cat. */
export function catModelAt(layers: readonly CatLayer[]): ModelPart[] {
  if (!layers.length) return [];
  const first = localParts(layers[0].prop);
  if (layers.length === 1) return first;
  const second = localParts(layers[1].prop),
    t = layers[1].alpha;
  const mix = (a: number, b: number) => a + (b - a) * t;
  const vertex = (a: ModelVertex, b: ModelVertex): ModelVertex => ({
    x: mix(a.x, b.x),
    y: mix(a.y, b.y),
    z: mix(a.z, b.z),
  });
  return first.map((a, index) => {
    const b = second[index];
    if (a.kind === 'box' && b?.kind === 'box')
      return {
        ...a,
        x: mix(a.x, b.x),
        y: mix(a.y, b.y),
        z: mix(a.z, b.z),
        width: mix(a.width, b.width),
        depth: mix(a.depth, b.depth),
        height: mix(a.height, b.height),
      };
    if (a.kind === 'face' && b?.kind === 'face')
      return { ...a, points: a.points.map((point, i) => vertex(point, b.points[i])) };
    throw new Error('Cat pose model topology mismatch');
  });
}

/** Reuse one canvas, repainting a single continuous articulated silhouette. */
export function paintCatMesh(painter: Painter, layers: readonly CatLayer[], shadow: boolean): void {
  const c = painter.ctx;
  c.save();
  c.setTransform(1, 0, 0, 1, 0, 0);
  c.clearRect(0, 0, painter.canvas.width, painter.canvas.height);
  c.restore();
  paintModel(painter, catModelAt(layers));
  if (shadow) {
    c.save();
    c.globalCompositeOperation = 'destination-over';
    c.translate(-5.6, -10);
    painter.shadow(0.8, 0.45);
    c.restore();
  }
}
