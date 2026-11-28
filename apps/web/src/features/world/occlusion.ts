import { propBounds } from './art/prop-frame';
import type { Point, Rect, WorldProp } from './types';

/** The view ray points along +x/+y: a prop cannot hide an actor beyond either front face. */
export function actorOccluders(props: readonly WorldProp[], actor: Point, area: Rect): WorldProp[] {
  return props.filter(prop => {
    if (prop.height < 0.1 || actor.x >= prop.x + prop.width || actor.y >= prop.y + prop.depth)
      return false;
    // The Painter's own allocation; shadows are excluded from masks.
    const bounds = propBounds(prop);
    return (
      bounds.x < area.x + area.width &&
      bounds.x + bounds.width > area.x &&
      bounds.y < area.y + area.height &&
      bounds.y + bounds.height > area.y
    );
  });
}
