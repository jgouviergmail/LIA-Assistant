/**
 * The pictures and videos an answer places, as its HTML carries them (`data-media-set`,
 * owner rules 2026-12-11: the media are in the answer, where the response model put them).
 *
 * The server's shapes are `Medium` and `MediaSet`
 * (`apps/api/src/domains/agents/data_registry/media.py`), held equal by
 * `test_web_strict_objects_guard.py` and `test_web_closed_lists_guard.py`. The page still
 * checks every address it hands the browser: a picture is https or an inline WebP the
 * server re-encoded, a link is https — whatever the attribute says.
 */

import { z } from '@/lib/zod';

/** The most media one answer shows (`ANSWER_MEDIA_MAX`). */
const ANSWER_MEDIA_MAX_ITEMS = 12;

/**
 * The longest attribute the page reads: twelve media, each at most an inline WebP of
 * `MEDIA_PICTURE_ENCODED_MAX_BYTES` in base64, with room for their words.
 */
export const ANSWER_MEDIA_MAX_CHARS = 4_000_000;

const mediumSchema = z.strictObject({
  kind: z.enum(['image', 'video']),
  src: z.string().nullable(),
  link: z.string().nullable(),
  caption: z.string().nullable(),
});

export const mediaSetSchema = z.strictObject({
  version: z.literal(1),
  items: z.array(mediumSchema).max(ANSWER_MEDIA_MAX_ITEMS),
  omitted: z.number().int().nonnegative(),
  cut: z.boolean(),
});

export type Medium = z.infer<typeof mediumSchema>;
export type MediaSet = z.infer<typeof mediaSetSchema>;

/** What WHATWG and Python parse apart is refused on both sides: blanks, controls, backslashes. */
const UNSAFE_ADDRESS_CHARACTERS = /[\u0000- \u007f\\]/;
const INLINE_PICTURE = /^data:image\/webp;base64,[A-Za-z0-9+/]+={0,2}$/;

/** An https address the browser may load or open, credential-free; null otherwise. */
export function httpsAddress(value: string | null): string | null {
  if (!value || UNSAFE_ADDRESS_CHARACTERS.test(value)) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && !url.username && !url.password ? value : null;
  } catch {
    return null;
  }
}

/** A picture the page may draw: an https address, or the WebP the server re-encoded. */
export function pictureSource(value: string | null): string | null {
  if (value && INLINE_PICTURE.test(value)) return value;
  return httpsAddress(value);
}

/** The site a link opens on, named to the person before they leave the page. */
export function linkHost(link: string): string {
  return new URL(link).hostname.replace(/^www\./, '');
}
