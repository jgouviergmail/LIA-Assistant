import { useEffectRequest } from '@/hooks/useEffectRequest';
/**
 * Hook for fetching available calendars or task lists from a connected provider.
 * Used by PreferenceDropdown to populate the selection dropdown.
 */

import { useState, useCallback } from 'react';
import apiClient from '@/lib/api-client';
import { logger } from '@/lib/logger';
import { PREFERENCE_FIELDS } from '../constants';

export interface ConnectorItem {
  name: string;
  isDefault: boolean;
  accessRole?: string;
}

interface CalendarApiItem {
  name: string;
  is_default: boolean;
  access_role: string;
}

interface TaskListApiItem {
  name: string;
  is_default: boolean;
}

interface UseConnectorItemsReturn {
  items: ConnectorItem[];
  /** Nothing to show yet for this connector: neither its items nor a failure. */
  loading: boolean;
  /** A re-read while the items, or their failure, stay on screen (the refresh button). */
  refreshing: boolean;
  /** The last read of THIS connector failed; kept until one of its reads lands. */
  error: boolean;
  refetch: () => void;
}

function isCalendarConnector(connectorType: string): boolean {
  const prefField = PREFERENCE_FIELDS[connectorType] || '';
  return prefField === 'default_calendar_name';
}

export function useConnectorItems(
  connectorId: string,
  connectorType: string
): UseConnectorItemsReturn {
  // What a read answered, and which connector a failure belongs to: a re-read
  // keeps both on screen until its own answer lands (owner rule 2026-11-26).
  const key = `${connectorType}:${connectorId}`;
  const [answer, setAnswer] = useState<{ key: string; items: ConnectorItem[] } | null>(null);
  const [failedKey, setFailedKey] = useState<string | null>(null);
  const [reading, setReading] = useState(true);

  const isCalendar = isCalendarConnector(connectorType);

  // The automatic read and the retry share one generation (`useEffectRequest`):
  // a newer read, or the unmount, aborts the one in flight at its transport.
  const fetchItems = useCallback(
    async (signal: AbortSignal) => {
      setReading(true);

      try {
        if (isCalendar) {
          const response = await apiClient.get<{ items: CalendarApiItem[] }>(
            `/connectors/${connectorId}/calendars`,
            { signal }
          );
          if (signal.aborted) return;
          setAnswer({
            key,
            items: (response.items || []).map(item => ({
              name: item.name,
              isDefault: item.is_default,
              accessRole: item.access_role,
            })),
          });
        } else {
          const response = await apiClient.get<{ items: TaskListApiItem[] }>(
            `/connectors/${connectorId}/task-lists`,
            { signal }
          );
          if (signal.aborted) return;
          setAnswer({
            key,
            items: (response.items || []).map(item => ({
              name: item.name,
              isDefault: item.is_default,
            })),
          });
        }
        setFailedKey(null);
      } catch (err) {
        if (signal.aborted) return;
        logger.error('Failed to fetch connector items', err as Error, {
          component: 'useConnectorItems',
          connectorId,
          connectorType,
        });
        setFailedKey(key);
      } finally {
        if (!signal.aborted) setReading(false);
      }
    },
    [connectorId, connectorType, isCalendar, key]
  );

  const rerun = useEffectRequest(fetchItems);
  const refetch = useCallback(() => void rerun(), [rerun]);
  const answered = answer?.key === key;
  const error = failedKey === key;
  return {
    items: answered ? answer.items : [],
    // A new connector's read always starts on its own: nothing shown means loading.
    loading: !answered && !error,
    refreshing: reading && (answered || error),
    error,
    refetch,
  };
}
