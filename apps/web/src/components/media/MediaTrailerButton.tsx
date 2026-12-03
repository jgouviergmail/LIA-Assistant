'use client';

import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { PlayCircle } from '@/lib/icons';
import type { CinemaTrailer } from '@/types/media';

/** The same explicit external action in a Cinema or Stream detail. */
export function MediaTrailerButton({ trailer }: { trailer: CinemaTrailer }) {
  const { t } = useTranslation();
  return (
    <Button asChild variant="outline">
      <a href={trailer.url} target="_blank" rel="noopener noreferrer">
        <PlayCircle aria-hidden="true" />
        {t(
          trailer.kind === 'Teaser' ? 'media.cinema.film.teaser' : 'media.cinema.film.trailer'
        )}{' '}
        <span className="sr-only">{t('media.cinema.film.opens_youtube')}</span>
      </a>
    </Button>
  );
}
