'use client';

/**
 * The person's favourite channels, changed at once on screen, through the ONE writer of
 * their Media choices (`use-media-preferences-writer.ts`: one save at a time, the whole
 * list each time, a failure put back and said).
 *
 * A star past the number the API holds is refused at once, with that number.
 */

import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import type { MediaPreferencesWriter } from './use-media-preferences-writer';

const NO_FAVORITES: readonly string[] = [];

export function toggled(list: readonly string[], sourceId: string): string[] {
  return list.includes(sourceId) ? list.filter(id => id !== sourceId) : [...list, sourceId];
}

export function useFavoriteChannels(writer: MediaPreferencesWriter) {
  const { t } = useTranslation();
  const list = writer.shown?.favorite_channels ?? NO_FAVORITES;

  const toggle = (sourceId: string) => {
    // Built on the list not sent yet, so that two quick stars add up.
    const current = writer.latest().favorite_channels ?? list;
    const ceiling = writer.shown?.favorite_channels_max;
    if (!current.includes(sourceId) && ceiling !== undefined && current.length >= ceiling) {
      toast.error(t('media.tv.channel.favorite_limit', { max: ceiling }));
      return;
    }
    writer.change({ favorite_channels: toggled(current, sourceId) });
  };

  return {
    list,
    set: new Set(list),
    /** Whether the person's choices were read: until then no star can be trusted. */
    ready: writer.ready,
    toggle,
  };
}

export type FavoriteChannels = ReturnType<typeof useFavoriteChannels>;
