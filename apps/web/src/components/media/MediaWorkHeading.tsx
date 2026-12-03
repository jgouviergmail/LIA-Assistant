'use client';

/** Shared Cinema/Stream sheet heading: the whole poster, title and optional backdrop. */
import { useTranslation } from 'react-i18next';
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Film } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { MediaImage } from './MediaImage';
import { MEDIA_SHEET_HERO } from './media-sheet';

export function MediaWorkHeading({
  title,
  originalTitle,
  posterUrl,
  backdropUrl,
}: {
  title: string;
  originalTitle?: string | null;
  posterUrl?: string | null;
  backdropUrl?: string | null;
}) {
  const { t } = useTranslation();
  const original = originalTitle && originalTitle !== title ? originalTitle : null;
  return (
    <>
      {backdropUrl ? (
        <MediaImage src={backdropUrl} icon={Film} eager className={MEDIA_SHEET_HERO} />
      ) : null}
      <div
        className={cn(
          'flex flex-wrap items-start gap-3 px-4 sm:px-6',
          !backdropUrl && 'pt-4 sm:pt-6'
        )}
      >
        <MediaImage
          src={posterUrl ?? null}
          icon={Film}
          fit="contain"
          eager
          className={cn(
            'relative aspect-[2/3] w-20 shrink-0 rounded-lg border bg-card shadow-[var(--lia-shadow-md)] sm:w-28',
            backdropUrl && '-mt-12'
          )}
        />
        <DialogHeader
          className={cn('min-w-0 flex-1 basis-[12em] text-left', backdropUrl ? 'pt-2' : 'pr-8')}
        >
          <DialogTitle className="break-words text-xl leading-snug">{title}</DialogTitle>
          <DialogDescription className={original ? 'break-words' : 'sr-only'}>
            {original ? t('media.cinema.film.original_title', { title: original }) : title}
          </DialogDescription>
        </DialogHeader>
      </div>
    </>
  );
}
