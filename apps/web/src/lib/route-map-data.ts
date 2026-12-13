/**
 * Closed display-only data, bounded again when reading old/untrusted archives.
 *
 * A route card's `data-route-map` attribute is the server's `RouteMapV1`
 * (`domains/agents/display/components/route_map.py`), read through the door (`jsonText`,
 * `useAnswerPart`) and held to that model by `test_web_strict_objects_guard.py` (ADR-411).
 * The structure is refused whole and said; a measure the page cannot read is unknown.
 */
import { z } from '@/lib/zod';

export interface MapPoint {
  lat: number;
  lng: number;
}
export interface MapRoute {
  id: string;
  path: MapPoint[];
  distance_meters: number | null;
  duration_seconds: number | null;
}
export interface RouteMapData {
  primary_id: string;
  routes: MapRoute[];
  omitted_count: number;
}

/** The longest attribute a route card's map is read from. */
export const ROUTE_MAP_MAX_CHARS = 810_000;
/** The most points the routes of one map draw together. */
export const MAX_ROUTE_POINTS = 25_000;

/**
 * A route's line, from the encoded polyline format, bounded on the earth.
 *
 * @param value - The encoded line.
 * @returns At least two points, or null for a line the map cannot draw.
 */
export function decodePolyline(value: unknown): MapPoint[] | null {
  if (
    typeof value !== 'string' ||
    value.length > 100_000 ||
    !/^(?:[\x5f-\x7e]{0,6}[\x3f-\x5e]){2,}$/.test(value)
  )
    return null;
  const encoded = value;
  const points: MapPoint[] = [];
  let index = 0,
    lat = 0,
    lng = 0;
  function delta(): number {
    let group = 0,
      digits = 0,
      valueDigit: number;
    do {
      valueDigit = encoded.charCodeAt(index++) - 63;
      group += (valueDigit & 31) * 2 ** (digits++ * 5);
    } while (valueDigit >= 32);
    return group % 2 ? -Math.floor(group / 2) - 1 : group / 2;
  }
  while (index < value.length) {
    lat += delta();
    lng += delta();
    if (
      Math.abs(lat) > 9_000_000 ||
      Math.abs(lng) > 18_000_000 ||
      index > value.length ||
      points.length >= MAX_ROUTE_POINTS
    )
      return null;
    points.push({ lat: lat / 100_000, lng: lng / 100_000 });
  }
  return points.length >= 2 ? points : null;
}

/** A measure the provider gave: a safe non-negative integer, else unknown, never coerced. */
function measureOf(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

const routeSchema = z
  .object({
    id: z.string().regex(/^route-[0-7]$/),
    polyline: z.string(),
    // Secondary: a measure absent or unreadable is unknown, and the route is still drawn
    // (`measureOf`, in the map's transform below).
    distance_meters: z.unknown().optional(),
    duration_seconds: z.unknown().optional(),
  })
  .strict();

/** The `data-route-map` attribute, as the map draws it. */
export const routeMapSchema = z
  .object({
    version: z.literal(1),
    primary_id: z.string(),
    routes: z.array(routeSchema).min(1).max(8),
    omitted_count: z.number().int().nonnegative().max(8),
  })
  .strict()
  .superRefine((value, context) => {
    const ids = value.routes.map(route => route.id);
    if (new Set(ids).size !== ids.length || !ids.includes(value.primary_id))
      context.addIssue({ code: 'custom', message: 'Each route once, the first one drawn' });
  })
  .transform((value, context): RouteMapData => {
    const routes: MapRoute[] = [];
    let points = 0;
    for (const route of value.routes) {
      const path = decodePolyline(route.polyline);
      if (!path || (points += path.length) > MAX_ROUTE_POINTS) {
        context.addIssue({ code: 'custom', message: 'A line the map cannot draw' });
        return z.NEVER;
      }
      routes.push({
        id: route.id,
        path,
        distance_meters: measureOf(route.distance_meters),
        duration_seconds: measureOf(route.duration_seconds),
      });
    }
    return { primary_id: value.primary_id, routes, omitted_count: value.omitted_count };
  });
