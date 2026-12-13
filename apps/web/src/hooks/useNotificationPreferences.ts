'use client';

/**
 * The person's channels per event (ADR-406): push, toast and banner, one switch at a time.
 *
 * A switch is ONE request naming one channel of one event, merged atomically by the
 * server: two devices flipping two switches at once never undo each other. The switch
 * moves at once; the server's row settles it, and a refused write reads the grid again.
 */

import { useCallback, useState } from 'react';
import { useApiMutation } from '@/hooks/useApiMutation';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import { useAuth } from '@/hooks/useAuth';
import type { NotificationChannel, NotificationEvent } from '@/lib/notifications/events';
import type {
  EventChannels,
  NotificationChannelUpdate,
  NotificationPreferences,
} from '@/types/notifications';

/** The identity of one switch, as the busy set names it. */
export function switchKey(event: NotificationEvent, channel: NotificationChannel): string {
  return `${event}:${channel}`;
}

export interface UseNotificationPreferencesResult {
  preferences: NotificationPreferences | undefined;
  error: Error | null;
  /** The first read is in flight (a re-read keeps the grid shown: `refreshing`). */
  loading: boolean;
  refreshing: boolean;
  /** Read the grid again (after a failed read). */
  refresh: () => Promise<void>;
  /** The switches whose write is in flight (`switchKey`). */
  busy: ReadonlySet<string>;
  setChannel: (
    event: NotificationEvent,
    channel: NotificationChannel,
    enabled: boolean
  ) => Promise<boolean>;
}

/**
 * The grid with ONE channel of one event set. Each answer settles only the switch it
 * names: two switches of a row flipped at once answer in any order, and the earlier
 * answer's row does not yet carry the later switch.
 */
function withChannel(
  current: NotificationPreferences | undefined,
  event: NotificationEvent,
  channel: NotificationChannel,
  enabled: boolean
): NotificationPreferences | undefined {
  if (!current) return current;
  return {
    ...current,
    events: current.events.map(item =>
      item.event === event ? { ...item, [channel]: enabled } : item
    ),
  };
}

export function useNotificationPreferences(): UseNotificationPreferencesResult {
  const { user } = useAuth();
  const { data, error, loading, refreshing, refetch, acceptUpdate } =
    useApplicationAccountQuery<NotificationPreferences>(
      '/notifications/preferences',
      'useNotificationPreferences'
    );
  // The assistant switched a channel (ADR-406): the grid on screen reads it again.
  useApplicationResourceSync(user?.id, 'notification_preferences', refetch);
  const { mutate } = useApiMutation<NotificationChannelUpdate, EventChannels>({
    method: 'PATCH',
    componentName: 'useNotificationPreferences',
    retainResponse: false,
  });
  const [busy, setBusy] = useState<ReadonlySet<string>>(() => new Set());

  const setChannel = useCallback(
    async (event: NotificationEvent, channel: NotificationChannel, enabled: boolean) => {
      const key = switchKey(event, channel);
      setBusy(current => new Set(current).add(key));
      acceptUpdate(current => withChannel(current, event, channel, enabled));
      try {
        const row = await mutate('/notifications/preferences', { event, channel, enabled });
        if (row) acceptUpdate(current => withChannel(current, event, channel, row[channel]));
        return true;
      } catch {
        // Refused: the grid shows what the server keeps, never the switch it refused.
        await refetch();
        return false;
      } finally {
        setBusy(current => {
          const next = new Set(current);
          next.delete(key);
          return next;
        });
      }
    },
    [acceptUpdate, mutate, refetch]
  );

  return { preferences: data, error, loading, refreshing, refresh: refetch, busy, setChannel };
}
