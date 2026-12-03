'use client';

/**
 * The ONE writer of a person's Media choices, on every surface that changes them
 * (the guide's stars, the settings section).
 *
 * A change shows at once: the screen reads the server's choices with the changes
 * not yet saved laid over them. Saves leave ONE at a time; changes made while one
 * is under way leave together after it, merged (each `PATCH` carries only the
 * fields it changes, the favourites as a whole list), so the server ends on the
 * person's last word whatever the network reorders. A failed save is not dropped:
 * its fields ride with the next change, and when none follows the server's choices
 * come back on screen and the failure is said.
 */

import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import type { UseApiQueryResult } from '@/hooks/useApiQuery';
import { useSaveMediaPreferences } from '@/hooks/useMedia';
import type { MediaPreferences, MediaPreferencesChange } from '@/types/media';

/** The server's choices with a change not yet saved laid over them. */
export function withChange(
  saved: MediaPreferences,
  change: MediaPreferencesChange
): MediaPreferences {
  const shown: MediaPreferences = { ...saved };
  if (change.tv_view !== undefined) shown.tv_view = change.tv_view;
  if (change.cinema_view !== undefined) shown.cinema_view = change.cinema_view;
  if (change.favorite_channels !== undefined) shown.favorite_channels = change.favorite_channels;
  if (change.airing_alerts !== undefined) shown.airing_alerts = change.airing_alerts;
  // A value sent as null follows the instance's again: what is shown waits for the answer.
  if (change.airing_alert_lead_hours != null) {
    shown.airing_alert_lead_hours = change.airing_alert_lead_hours;
  }
  if (change.airing_alert_start_hour != null) {
    shown.airing_alert_start_hour = change.airing_alert_start_hour;
  }
  if (change.airing_alert_end_hour != null) {
    shown.airing_alert_end_hour = change.airing_alert_end_hour;
  }
  if (change.reminder_lead_minutes != null) {
    shown.reminder_lead_minutes = change.reminder_lead_minutes;
  }
  if (change.favorite_tv_genres !== undefined) {
    shown.favorite_tv_genres = change.favorite_tv_genres;
  }
  if (change.favorite_cinema_genres !== undefined) {
    shown.favorite_cinema_genres = change.favorite_cinema_genres;
  }
  if (change.country !== undefined) {
    // « Follow my language » resolves on the server: the country shown waits for its answer.
    shown.country_chosen = change.country;
    if (change.country !== null) shown.country = change.country;
  }
  return withStreamChange(shown, change);
}

/** Stream's nullable kind is an explicit choice; omitted fields keep their record. */
function withStreamChange(
  shown: MediaPreferences,
  change: MediaPreferencesChange
): MediaPreferences {
  if (change.stream_view !== undefined) shown.stream_view = change.stream_view;
  if (change.stream_kind !== undefined) shown.stream_kind = change.stream_kind;
  if (change.favorite_stream_platforms !== undefined)
    shown.favorite_stream_platforms = change.favorite_stream_platforms;
  if (change.favorite_stream_movie_genres !== undefined)
    shown.favorite_stream_movie_genres = change.favorite_stream_movie_genres;
  if (change.favorite_stream_tv_genres !== undefined)
    shown.favorite_stream_tv_genres = change.favorite_stream_tv_genres;
  return shown;
}

export function useMediaPreferencesWriter(
  preferences: UseApiQueryResult<MediaPreferences>,
  /** What a failure says, in the words of the surface that made the change. */
  failedKey: string
) {
  const { t } = useTranslation();
  const { mutate } = useSaveMediaPreferences();
  // What is shown over the server's choices until every save has answered.
  const [pending, setPending] = useState<MediaPreferencesChange | null>(null);
  const sending = useRef(false);
  // The fields not sent yet, merged.
  const queued = useRef<MediaPreferencesChange | null>(null);

  // Read through a function: a change queued during a save's `await` must be seen, and
  // TypeScript would otherwise keep the field narrowed to the `null` written before it.
  const takeQueued = (): MediaPreferencesChange | null => {
    const change = queued.current;
    queued.current = null;
    return change;
  };

  const flush = async () => {
    sending.current = true;
    for (let next = takeQueued(); next !== null; next = takeQueued()) {
      try {
        const saved = await mutate('/media/preferences', next);
        if (saved) preferences.acceptData(saved);
      } catch {
        const later = takeQueued();
        if (later === null) {
          toast.error(t(failedKey));
          break;
        }
        // A later change follows: the failed fields ride with it, the later ones winning.
        queued.current = { ...next, ...later };
      }
    }
    setPending(null);
    sending.current = false;
  };

  const change = (patch: MediaPreferencesChange) => {
    queued.current = { ...(queued.current ?? {}), ...patch };
    setPending(current => ({ ...(current ?? {}), ...patch }));
    if (!sending.current) void flush();
  };

  const saved = preferences.data;
  return {
    /** Whether the person's choices were read: until then nothing shown can be trusted. */
    ready: saved !== undefined,
    /** The choices as the person sees them: the server's, with their changes over them. */
    shown: saved && pending ? withChange(saved, pending) : saved,
    /** Whether a change is still on its way. */
    saving: pending !== null,
    /** The changes queued and not sent yet, laid over what is shown (for a change built on it). */
    latest: (): MediaPreferencesChange => queued.current ?? {},
    change,
  };
}

export type MediaPreferencesWriter = ReturnType<typeof useMediaPreferencesWriter>;
