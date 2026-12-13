'use client';

import { useMemo, useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { InlinePlaceCarousel } from '@/components/ui/inline-place-carousel';
import { useAnswerItems } from '@/hooks/useAnswerPart';
import { CONVERSATION_MESSAGES } from '@/lib/answer-origins';
import {
  formerPlacePhotos,
  PLACE_PHOTOS_MAX_CHARS,
  placePhotoItemSchema,
  placePhotoOf,
} from '@/lib/place-photos';
import { jsonText } from '@/lib/server-answer';
import { usePlaceFoldedFrame } from './use-place-folded-frame';

export function PlacePhotoWrapper({
  children,
  'data-place-photos': enrichedValue,
  'data-photo-urls': legacyValue,
  ...props
}: {
  children?: ReactNode;
  [key: string]: unknown;
}) {
  const { t } = useTranslation();
  const frameRef = useRef<HTMLDivElement>(null);
  usePlaceFoldedFrame(frameRef);
  const enriched = typeof enrichedValue === 'string' ? enrichedValue : undefined;
  const legacy = typeof legacyValue === 'string' ? legacyValue : undefined;
  // The server's photos are its contract, read through the door; the former attribute is the
  // model's own markup, read as it always was and never reported.
  const served = useAnswerItems(
    placePhotoItemSchema,
    useMemo(() => jsonText(enriched, PLACE_PHOTOS_MAX_CHARS), [enriched]),
    { ...CONVERSATION_MESSAGES, part: 'place_photos' }
  );
  const photos = useMemo(
    () =>
      enriched === undefined
        ? formerPlacePhotos(legacy)
        : served.flatMap(item => placePhotoOf(item) ?? []),
    [enriched, legacy, served]
  );
  const suppliedName = props['data-place-name'];
  const alt =
    typeof suppliedName === 'string' && suppliedName.trim()
      ? suppliedName
      : t('gallery.place_photo');
  const suppliedClass = props.className;
  const className = typeof suppliedClass === 'string' ? suppliedClass : 'lia-place__photo';
  // Historical single-photo markup retains its original alt text and child behavior.
  if (!photos.length || (!enriched && photos.length === 1))
    return (
      <div ref={frameRef} className={className}>
        {children}
      </div>
    );
  return (
    <div ref={frameRef} className={className}>
      <InlinePlaceCarousel
        images={photos.map(photo => photo.url)}
        photoAuthors={photos.map(photo => photo.authors)}
        sourceUrls={photos.map(photo => photo.sourceUrl)}
        alt={alt}
      />
    </div>
  );
}
