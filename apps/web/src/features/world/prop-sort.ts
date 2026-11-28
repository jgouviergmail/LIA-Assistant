import type { PropKind, WorldProp } from './types';

/**
 * What is strung between two posts, far longer than it is deep. The far-corner depth
 * key places such a span by its near end, so whatever stands along it falls on one
 * side of the key or the other by where it is, never by what it is in front of.
 */
const SPANS: ReadonlySet<PropKind> = new Set(['garland']);

const depthKey = (prop: WorldProp) => prop.x + prop.y + prop.width + prop.depth;

/**
 * Whether one of two props is wholly behind the other on an axis, and which. Null
 * when their horizontal projections are disjoint (they cannot obscure one another),
 * or when their footprints intersect or separate both ways: the depth key stands.
 */
function behind(prop: WorldProp, other: WorldProp): [first: WorldProp, last: WorldProp] | null {
  if (
    prop.x - prop.y - prop.depth >= other.x - other.y + other.width ||
    other.x - other.y - other.depth >= prop.x - prop.y + prop.width
  )
    return null;
  const otherBehind = other.x + other.width <= prop.x || other.y + other.depth <= prop.y,
    propBehind = prop.x + prop.width <= other.x || prop.y + prop.depth <= other.y;
  if (otherBehind === propBehind) return null;
  return propBehind ? [prop, other] : [other, prop];
}

/**
 * Whether the one in front can be drawn over the one behind at all. On one screen
 * column a step back on the ground is a step up of half its length, and a height is
 * drawn whole: past its own height, the one in front no longer reaches the other.
 */
function reaches(first: WorldProp, last: WorldProp): boolean {
  const gap = Math.max(last.x - first.x - first.width, last.y - first.y - first.depth);
  return gap < last.height;
}

/** A long furnishing must stay on the same side of every overlapping wall tile, and
 * whatever stands along a span on the same side of the whole span.
 * The far-corner depth key alone interleaves the middle tiles with the furniture.
 * Build these constraints only when the layout changes, not on each frame. */
function occlusionPredecessors(props: readonly WorldProp[]): Map<string, WorldProp[]> {
  const walls = props.filter(p => p.kind === 'partition'),
    spans = props.filter(p => SPANS.has(p.kind)),
    predecessors = new Map<string, WorldProp[]>();
  const order = (pair: [WorldProp, WorldProp] | null) => {
    if (!pair) return;
    const previous = predecessors.get(pair[1].id) ?? [];
    previous.push(pair[0]);
    predecessors.set(pair[1].id, previous);
  };
  for (const prop of props) {
    if (prop.kind === 'partition' || prop.height < 0.1) continue;
    for (const wall of walls) order(behind(prop, wall));
  }
  if (!spans.length) return predecessors;
  // Only what a span can meet on screen is tied to it, and in depth order: what is
  // drawn early with the span keeps the order it had among its own.
  for (const prop of [...props].sort((a, b) => depthKey(a) - depthKey(b))) {
    if (prop.kind === 'partition' || prop.height < 0.1 || SPANS.has(prop.kind)) continue;
    for (const span of spans) {
      const pair = behind(prop, span);
      if (pair && reaches(...pair)) order(pair);
    }
  }
  return predecessors;
}

/** Preserve wall occlusion and mounted supports without changing collision footprints. */
export function sortProps(props: readonly WorldProp[]): WorldProp[] {
  const byId = new Map(props.map(p => [p.id, p])),
    predecessors = occlusionPredecessors(props),
    seen = new Set<string>(),
    visiting = new Set<string>(),
    result: WorldProp[] = [];
  const emit = (p: WorldProp) => {
    if (seen.has(p.id) || visiting.has(p.id)) return;
    visiting.add(p.id);
    const support = p.support ? byId.get(p.support) : null;
    if (support) emit(support);
    for (const previous of predecessors.get(p.id) ?? []) emit(previous);
    visiting.delete(p.id);
    seen.add(p.id);
    result.push(p);
  };
  for (const p of [...props].sort((a, b) => depthKey(a) - depthKey(b))) emit(p);
  return result;
}
