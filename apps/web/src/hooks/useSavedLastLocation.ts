'use client';

import { useCallback, useEffect, useRef } from 'react';
import apiClient from '@/lib/api-client';
import { logger } from '@/lib/logger';
import { useApplicationAccountState } from '@/hooks/useApplicationAccountState';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import type { User } from '@/lib/auth';

export interface LastLocationView {
  stored: boolean;
  lat: number | null;
  lon: number | null;
  accuracy: number | null;
  updated_at: string | null;
  stale: boolean;
}

/**
 * Late or foreign replies cannot replace the current account's saved position.
 *
 * A reply belongs to the account's CONSENT PERIOD — its id, and whether it
 * consents: a position read before a withdrawal never shows again after a new
 * consent, while a refreshed profile (a new user object for the same person and
 * consent) keeps it on screen, never a visible reload (owner rule 2026-11-26).
 */
export function useSavedLastLocation(user: User | null, optedIn: boolean) {
  const userId = user?.id;
  const period = userId ? `${userId}:${optedIn ? 'consented' : 'withdrawn'}` : undefined;
  const [stored, setReply] = useApplicationAccountState<LastLocationView | null>(period, null);
  const [readFailed, setReadFailed] = useApplicationAccountState(period, false);
  const readSequence = useRef(0);
  const activeOwner = useRef(userId);
  const clearStored = useCallback(() => {
    if (!userId || activeOwner.current !== userId) return;
    readSequence.current += 1;
    setReply(null);
  }, [userId, setReply]);

  const fetchStored = useCallback(async () => {
    if (!userId) return;
    const sequence = ++readSequence.current;
    try {
      const data = await apiClient.get<LastLocationView>('/auth/me/last-location');
      if (sequence !== readSequence.current) return;
      setReply(data);
      setReadFailed(false);
    } catch (err) {
      logger.warn('last_known_location_stored_fetch_failed', {
        component: 'LastKnownLocationSection',
        error: String(err),
      });
      if (sequence === readSequence.current) setReadFailed(true);
      throw err;
    }
  }, [userId, setReply, setReadFailed]);

  // Initial fetch + refresh after toggle.
  useEffect(() => {
    activeOwner.current = userId;
    const sequence = readSequence.current;
    // Finish Strict Mode setup/cleanup before IO, matching the shared query owner.
    queueMicrotask(() => {
      if (optedIn && sequence === readSequence.current) void fetchStored().catch(() => {});
    });
    return () => {
      readSequence.current += 1;
      activeOwner.current = undefined;
    };
  }, [optedIn, fetchStored, userId]);
  const releaseRead = useCallback(() => {}, []);
  useApplicationResourceSync(optedIn ? userId : undefined, 'locations', fetchStored, releaseRead);

  return {
    stored: optedIn ? stored : null,
    readFailed: !!userId && readFailed,
    clearStored,
  };
}
