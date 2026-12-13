import { z } from '@/lib/zod';
import { decodePolyline, type MapRoute } from '@/lib/route-map-data';
import { tryReadAnswer } from '@/lib/server-answer';

const response = z
  .object({
    origin_source: z.enum(['browser', 'last_known', 'home']),
    origin_as_of: z.string().datetime({ offset: true }).nullable().optional(),
    travel_mode: z.enum(['WALK', 'DRIVE']),
    polyline: z.string().max(50_000),
    distance_meters: z.number().int().min(0).max(Number.MAX_SAFE_INTEGER),
    duration_seconds: z.number().int().min(0).max(Number.MAX_SAFE_INTEGER),
  })
  .strict()
  // A last known position is dated, or nothing says how old the route's start is.
  .refine(value => value.origin_source !== 'last_known' || !!value.origin_as_of)
  // The line is the route: one the map cannot draw is a refusal, never an empty map.
  .transform((source, context) => {
    const path = decodePolyline(source.polyline);
    if (!path) {
      context.addIssue({ code: 'custom', message: 'A line the map cannot draw' });
      return z.NEVER;
    }
    const route: MapRoute = {
      id: 'route-0',
      path,
      distance_meters: source.distance_meters,
      duration_seconds: source.duration_seconds,
    };
    return { ...source, route };
  });

/**
 * The route to a shown place, read through the door.
 *
 * @param value - The answer of `POST /connectors/google-maps/place-route`.
 * @returns The route with its drawable line, or null when the page cannot read it.
 */
export function parsePlaceRoute(value: unknown) {
  return tryReadAnswer(response, value, {
    method: 'POST',
    endpoint: '/connectors/google-maps/place-route',
  });
}

export type PlaceRoute = NonNullable<ReturnType<typeof parsePlaceRoute>>;
