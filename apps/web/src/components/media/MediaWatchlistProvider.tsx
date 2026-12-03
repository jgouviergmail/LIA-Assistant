'use client';

import { createContext, useContext, type ReactNode } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { useWorklistIds } from '@/hooks/useMediaWorklist';
import type { WatchlistScope } from '@/types/media-stream';
import { useWatchlistWriter } from './use-watchlist-writer';

const Context = createContext<{
  writer: ReturnType<typeof useWatchlistWriter>;
  ids: ReturnType<typeof useWorklistIds>;
} | null>(null);

function OwnedWatchlist({
  children,
  enabled,
  scope,
}: {
  children: ReactNode;
  enabled: boolean;
  scope: WatchlistScope;
}) {
  const ids = useWorklistIds(scope, enabled);
  const writer = useWatchlistWriter(ids, scope);
  return <Context.Provider value={{ ids, writer }}>{children}</Context.Provider>;
}

/** Account changes end the previous writer's lifetime and all its queued intentions. */
export function MediaWatchlistProvider({
  children,
  enabled,
  scope,
}: {
  children: ReactNode;
  enabled: boolean;
  scope: WatchlistScope;
}) {
  const { user } = useAuth();
  return (
    <OwnedWatchlist
      key={`${user?.id ?? ''}:${enabled}:${scope}`}
      scope={scope}
      enabled={enabled && user !== null}
    >
      {children}
    </OwnedWatchlist>
  );
}

export function useMediaWatchlist() {
  const value = useContext(Context);
  if (!value) throw new Error('MediaWatchlistProvider is required');
  return value;
}
