import { z } from '@/lib/zod';
import type { PlacePositionData } from './place-position-data';

/**
 * An archived point cannot supply executable URLs, credentials or extra fields: the card's
 * `data-location-map` attribute, read through the door (`jsonText`, `useAnswerPart`).
 */
export const locationMapSchema = z
  .object({
    version: z.literal(1),
    label: z.string().min(1).max(200),
    address: z.string().max(1000),
    position: z
      .object({
        lat: z.number().finite().min(-90).max(90),
        lng: z.number().finite().min(-180).max(180),
      })
      .strict(),
  })
  .strict();

export type LocationMapData = z.infer<typeof locationMapSchema>;

/** The longest attribute a location card is read from. */
export const LOCATION_MAP_MAX_CHARS = 16_384;

/** Adapt one address to the shared map's presentation contract, not the registry. */
export function locationMapPresentation(data: LocationMapData): PlacePositionData {
  return {
    version: 2,
    omitted_count: 0,
    unlocated_count: 0,
    places: [
      {
        ref: 'address',
        label: data.label,
        url: `https://www.google.com/maps/search/?api=1&query=${data.position.lat},${data.position.lng}`,
        position: data.position,
      },
    ],
  };
}
