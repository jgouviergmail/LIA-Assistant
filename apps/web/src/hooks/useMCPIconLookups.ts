'use client';

import { useEffect, useRef } from 'react';

import type { UserMCPServer } from '@/hooks/useUserMCPServers';

/**
 * Ask, once per server, for the icon lookups the listing says are due.
 *
 * One at a time: each lookup reaches out to the public web on the server side. Never
 * twice for a server while the page lives — the server claims the lookup too, so a
 * second tab asks for nothing. A failure leaves the default icon and the others asked;
 * a page that leaves asks nothing more (a lookup already sent finishes on the server).
 *
 * @param servers - The listing (each says whether its lookup is due).
 * @param lookUp - The lookup of one server (`useUserMCPServers().lookUpIcon`).
 */
export function useMCPIconLookups(
  servers: readonly UserMCPServer[],
  lookUp: (serverId: string) => Promise<unknown>
): void {
  const asked = useRef(new Set<string>());
  const due = servers
    .filter(server => server.icon_due)
    .map(server => server.id)
    .join(',');

  useEffect(() => {
    if (!due) return;
    let live = true;
    void (async () => {
      for (const serverId of due.split(',')) {
        if (!live) return;
        if (asked.current.has(serverId)) continue;
        asked.current.add(serverId);
        // An icon is decoration: a failed lookup leaves the default one, nothing to say.
        await lookUp(serverId).catch(() => undefined);
      }
    })();
    return () => {
      live = false;
    };
  }, [due, lookUp]);
}
