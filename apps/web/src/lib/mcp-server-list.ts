import type { UserMCPServer } from '@/hooks/useUserMCPServers';
import { normalizeSearchText } from '@/lib/utils';

/** How the list is ordered. */
export const MCP_SERVER_LIST_SORTS = ['name', 'recent'] as const;
export type MCPServerListSort = (typeof MCP_SERVER_LIST_SORTS)[number];

/** Which servers the chips keep: every one, the ones switched on, the ones switched off. */
export type MCPServerStateFilter = 'all' | 'active' | 'inactive';

export interface MCPServerListCriteria {
  q: string;
  state: MCPServerStateFilter;
  sort: MCPServerListSort;
}

/**
 * The servers the page shows: the search words (case and accents ignored), the state
 * chips (switched on or off — the person's switch), then the order. A pure reading of the
 * list the API returned: nothing is fetched again and nothing is counted twice.
 */
export function visibleMCPServers(
  servers: readonly UserMCPServer[],
  { q, state, sort }: MCPServerListCriteria
): UserMCPServer[] {
  const words = normalizeSearchText(q.trim());
  const kept = servers.filter(
    server =>
      (state === 'all' || server.is_enabled === (state === 'active')) &&
      (!words || normalizeSearchText(server.name).includes(words))
  );
  return kept.sort((a, b) =>
    sort === 'recent'
      ? b.created_at.localeCompare(a.created_at) || a.id.localeCompare(b.id)
      : a.name.localeCompare(b.name) || a.id.localeCompare(b.id)
  );
}
