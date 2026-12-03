'use client';

/**
 * « To watch »: a bookmark keeping a film in the person's list, or taking it out
 * (`aria-pressed`), through the ONE writer of the list (`use-watchlist-writer.ts`).
 *
 * On a poster it is an icon named with its film, since several sit side by side; on the
 * film's page it says its word. Its name never changes with its state: the pressed state,
 * and a bookmark filled, say that the film is kept. Until the films kept were read it is
 * not drawn, since no state could be trusted.
 */

import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { Bookmark } from '@/lib/icons';
import { cn } from '@/lib/utils';
import type { WatchlistWriter } from './use-watchlist-writer';

interface WatchToggleProps {
  writer: WatchlistWriter;
  tmdbId: number;
  title: string;
  /** `icon`: a poster's corner; `labelled`: the film's page. */
  shape: 'icon' | 'labelled';
  className?: string;
}

export function WatchToggle({ writer, tmdbId, title, shape, className }: WatchToggleProps) {
  if (!writer.ready) return null;
  return (
    <WatchButton
      kept={writer.isKept(tmdbId)}
      onToggle={() => writer.toggle(tmdbId)}
      identity={String(tmdbId)}
      title={title}
      shape={shape}
      className={className}
    />
  );
}

/** Shared presentation; the owner supplies a fully qualified identity and intent. */
export function WatchButton({
  kept,
  onToggle,
  identity,
  title,
  shape,
  className,
}: {
  kept: boolean;
  onToggle: () => void;
  identity: string;
  title: string;
  shape: 'icon' | 'labelled';
  className?: string;
}) {
  const { t } = useTranslation();
  const shared = {
    type: 'button' as const,
    'aria-pressed': kept,
    onClick: onToggle,
    ...focusKeyProps('watch', identity),
  };
  if (shape === 'icon') {
    return (
      <Button
        {...shared}
        size="icon-sm"
        variant={kept ? 'default' : 'secondary'}
        aria-label={t('media.watchlist.toggle_named', { title })}
        // A 32 px square on a narrow poster; its hit area stays a touch target.
        className={cn(
          "shadow-[var(--lia-shadow-sm)] after:absolute after:-inset-1.5 after:content-['']",
          className
        )}
      >
        <Bookmark className={cn(kept && 'fill-current')} aria-hidden="true" />
      </Button>
    );
  }
  return (
    <Button {...shared} variant={kept ? 'default' : 'outline'} className={className}>
      <Bookmark className={cn(kept && 'fill-current')} aria-hidden="true" />
      {t('media.watchlist.toggle')}
    </Button>
  );
}
