'use client';

/**
 * Shared Cinema/Stream sheet heading: the whole poster, title and optional backdrop.
 *
 * A work opened from inside an open sheet (a filmography's poster, ADR-401 amendment
 * 2026-12-17) takes that sheet's place: the sheet starts again at its top and its title takes
 * the keyboard, which the pressed poster held — never when the sheet opens, whose focus is the
 * dialog's own.
 */
import { useLayoutEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { focusIsLost } from '@/hooks/useFocusKeeper';
import { Film } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { MediaImage } from './MediaImage';
import { MEDIA_SHEET_HERO } from './media-sheet';

/** The work a sheet shows: a heading of another work mounting in it replaces it. */
const SHOWN_MARK = 'data-work-shown';

/**
 * A heading drawn in place of another work's, in a sheet already open: back to its top. The
 * mark names the work, so drawing the same one again (a development double render) is no
 * replacement.
 */
function useTakesTheSheet(workKey: string) {
  const heading = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    const node = heading.current;
    const sheet = node?.closest<HTMLElement>('[role="dialog"]');
    if (!node || !sheet) return;
    const shown = sheet.getAttribute(SHOWN_MARK);
    sheet.setAttribute(SHOWN_MARK, workKey);
    const replaced = shown !== null && shown !== workKey;
    // The pressed poster left with the work before: the keyboard is nowhere, or on the sheet.
    if (!replaced || !(focusIsLost() || document.activeElement === sheet)) return;
    sheet.scrollTop = 0;
    node.focus({ preventScroll: true });
  }, [workKey]);
  return heading;
}

export function MediaWorkHeading({
  workKey,
  title,
  originalTitle,
  posterUrl,
  backdropUrl,
}: {
  /** The work's identity (`movie:603`): another one drawn in the open sheet replaces it. */
  workKey: string;
  title: string;
  originalTitle?: string | null;
  posterUrl?: string | null;
  backdropUrl?: string | null;
}) {
  const { t } = useTranslation();
  const heading = useTakesTheSheet(workKey);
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
          <DialogTitle
            ref={heading}
            tabIndex={-1}
            className="break-words text-xl leading-snug focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {title}
          </DialogTitle>
          <DialogDescription className={original ? 'break-words' : 'sr-only'}>
            {original ? t('media.cinema.film.original_title', { title: original }) : title}
          </DialogDescription>
        </DialogHeader>
      </div>
    </>
  );
}
