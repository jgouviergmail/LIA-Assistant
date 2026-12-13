/**
 * Runtime validation for photo data embedded in sanitized card attributes.
 *
 * `data-place-photos` is a list of the server's `PlacePhoto`
 * (`domains/agents/display/components/place_photo.py`), read item by item through the door
 * (`useAnswerItems`): an item whose shape the page cannot read is said and left out, and
 * `test_web_strict_objects_guard.py` holds the shape to the model (ADR-411). The former
 * `data-photo-urls` was the model's own markup: read leniently, as it always was, never said.
 * The page's own address rules then decide what is shown: an unsafe address is no photo, an
 * unsafe link no link, a nameless author no credit. Never a refusal.
 */
import { isSafeRedirectUrl } from './safe-navigation';
import { logger } from './logger';
import { z } from '@/lib/zod';

export interface PhotoAuthor {
  name: string;
  url: string;
  avatarUrl?: string;
}

export interface PlacePhoto {
  url: string;
  authors: PhotoAuthor[];
  sourceUrl?: string;
}

/** The longest attribute a place's photos are read from (one bound for every card attribute). */
export const PLACE_PHOTOS_MAX_CHARS = 512 * 1024;

function imageSource(value: unknown): value is string {
  if (typeof value !== 'string' || !value.trim() || /[\u0000-\u001f\u007f\\]/.test(value))
    return false;
  try {
    return ['https:', 'http:'].includes(new URL(value, 'https://lia.invalid').protocol);
  } catch {
    return false;
  }
}

const photoAuthor = z
  .object({
    name: z.string(),
    url: z.string(),
    avatar_url: z.string().optional(),
  })
  .strict();

/** One item of a place's photos: the server's photo, or a former bare address. */
export const placePhotoItemSchema = z.union([
  z.string(),
  z
    .object({
      url: z.string(),
      authors: z.array(photoAuthor).optional(),
      source_url: z.string().optional(),
    })
    .strict(),
]);
export type PlacePhotoItem = z.infer<typeof placePhotoItemSchema>;

function authorOf(author: z.infer<typeof photoAuthor>): PhotoAuthor[] {
  if (!author.name.trim()) return [];
  return [
    {
      name: author.name,
      url: isSafeRedirectUrl(author.url) ? author.url : '',
      avatarUrl: imageSource(author.avatar_url) ? author.avatar_url : undefined,
    },
  ];
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function formerAuthors(value: unknown): PhotoAuthor[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap(author =>
    record(author) && typeof author.name === 'string' && author.name.trim()
      ? [
          {
            name: author.name,
            url: isSafeRedirectUrl(author.url) ? author.url : '',
            avatarUrl: imageSource(author.avatar_url) ? author.avatar_url : undefined,
          },
        ]
      : []
  );
}

/**
 * The photos of the former `data-photo-urls`, which the model wrote in old answers. No answer
 * of the server's, so no contract either: read as it always was, item by item and leniently,
 * never reported; an unreadable list is logged, as it always was, and draws nothing.
 *
 * @param text - The former attribute's value.
 * @returns The photos it shows, in order.
 */
export function formerPlacePhotos(text: string | undefined): PlacePhoto[] {
  if (!text) return [];
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    logger.warn('place_photo_data_invalid', { component: 'PlacePhotoWrapper' });
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  return parsed.flatMap((candidate: unknown): PlacePhoto[] => {
    if (imageSource(candidate)) return [{ url: candidate, authors: [] }];
    if (!record(candidate) || !imageSource(candidate.url)) return [];
    return [
      {
        url: candidate.url,
        authors: formerAuthors(candidate.authors),
        sourceUrl: isSafeRedirectUrl(candidate.source_url) ? candidate.source_url : undefined,
      },
    ];
  });
}

/**
 * The photo an item shows once its addresses are judged.
 *
 * @param item - One item, as the door read it.
 * @returns The photo, or null when its image is no safe address.
 */
export function placePhotoOf(item: PlacePhotoItem): PlacePhoto | null {
  if (typeof item === 'string') return imageSource(item) ? { url: item, authors: [] } : null;
  if (!imageSource(item.url)) return null;
  return {
    url: item.url,
    authors: (item.authors ?? []).flatMap(authorOf),
    sourceUrl: isSafeRedirectUrl(item.source_url) ? item.source_url : undefined,
  };
}
