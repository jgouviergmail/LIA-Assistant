'use client';

/**
 * What the person saw of the feed, told when they leave it (ADR-422): the newest card the page
 * SHOWED, never sooner, so « new since your last visit » means what it says.
 *
 * One request per newer card shown, when the page is hidden or left (`keepalive`: a tab that
 * closes still tells it); a card older than what the server knows is never sent. The feed kept for
 * the next visit moves with it (`lib/feed/kept.ts`): that visit opens on the milestone the server
 * will answer, never on an older one.
 */
import { useCallback, useEffect, useRef } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { keepSeen } from '@/lib/feed/kept';

const SEEN = '/feed/seen';

function newer(candidate: string, than: string | null): boolean {
  return than === null || Date.parse(candidate) > Date.parse(than);
}

/**
 * @param newestShown - When the newest card on screen was added, or null before any shows.
 * @param serverSeen - What the server already knows was seen.
 * @param owner - The signed-in account, whose kept feed moves with what is told.
 */
export function useFeedSeen(
  newestShown: string | null,
  serverSeen: string | null,
  owner?: string
): void {
  const { mutate } = useApiMutation<{ up_to: string }, unknown>({
    method: 'POST',
    componentName: 'useFeedSeen',
  });
  const latest = useRef({ newestShown, serverSeen, owner });
  const sent = useRef<string | null>(null);

  useEffect(() => {
    latest.current = { newestShown, serverSeen, owner };
  }, [newestShown, serverSeen, owner]);

  const tell = useCallback(() => {
    const { newestShown: newest, serverSeen: seen, owner: account } = latest.current;
    if (!newest || !newer(newest, seen) || !newer(newest, sent.current)) return;
    sent.current = newest;
    void mutate(SEEN, { up_to: newest }, { keepalive: true }).catch(() => undefined);
    // Written now, the page about to go: the server moves forward only, so does the kept feed.
    if (account) keepSeen(account, newest);
  }, [mutate]);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') tell();
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('pagehide', tell);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('pagehide', tell);
      tell();
    };
  }, [tell]);
}
