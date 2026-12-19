import type { UserMCPServer } from '@/hooks/useUserMCPServers';
import { normalizeSearchText } from '@/lib/utils';

/**
 * How the list is ordered: by name, the newest first, the last used first (owner request
 * 2026-12-18: when LIA last called one of its tools), the most tools first.
 */
export const MCP_SERVER_LIST_SORTS = ['name', 'recent', 'last_used', 'tools'] as const;
export type MCPServerListSort = (typeof MCP_SERVER_LIST_SORTS)[number];

/** Which servers the chips keep: every one, the ones switched on, the ones switched off. */
export type MCPServerStateFilter = 'all' | 'active' | 'inactive';

export interface MCPServerListCriteria {
  q: string;
  state: MCPServerStateFilter;
  sort: MCPServerListSort;
}

/** By name, the id breaking a tie: the order every other one falls back on. */
function byName(a: UserMCPServer, b: UserMCPServer): number {
  return a.name.localeCompare(b.name) || a.id.localeCompare(b.id);
}

/** The newest use first; a server never used comes after every used one. */
function byLastUse(a: UserMCPServer, b: UserMCPServer): number {
  const left = a.last_used_at ?? null;
  const right = b.last_used_at ?? null;
  if (left === right) return byName(a, b);
  if (left === null) return 1;
  if (right === null) return -1;
  return Date.parse(right) - Date.parse(left) || byName(a, b);
}

const ORDERS: Record<MCPServerListSort, (a: UserMCPServer, b: UserMCPServer) => number> = {
  name: byName,
  recent: (a, b) => b.created_at.localeCompare(a.created_at) || a.id.localeCompare(b.id),
  last_used: byLastUse,
  tools: (a, b) => b.tool_count - a.tool_count || byName(a, b),
};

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
  return kept.sort(ORDERS[sort]);
}
