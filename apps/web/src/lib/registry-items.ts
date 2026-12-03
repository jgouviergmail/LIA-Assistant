/**
 * The kinds of registry item the stream and the history can hand the web (LARS).
 *
 * The API's `RegistryItemType` (`domains/agents/data_registry/models.py`) is the
 * authority; this tuple is held to it, literally, by
 * `apps/api/tests/unit/domains/agents/data_registry/test_registry_item_type_frontend_sync.py`.
 * Until native semantics lot 7 the web declared fourteen kinds by hand and merged the
 * others behind a type assertion: what an item is is now read against this list, at the
 * two doors that receive items (`lib/registry-decode.ts`).
 */

/** Every kind the API names, in its enum's order. */
export const REGISTRY_ITEM_TYPES = [
  'CONTACT',
  'EMAIL',
  'SMS',
  'EVENT',
  'TASK',
  'FILE',
  'CALENDAR',
  'PLACE',
  'LOCATION',
  'ROUTE',
  'WEATHER',
  'WIKIPEDIA_ARTICLE',
  'SEARCH_RESULT',
  'WEB_SEARCH',
  'HUE_LIGHT',
  'DRAFT',
  'CHART',
  'REMINDER',
  'WEB_PAGE',
  'MCP_RESULT',
  'MCP_APP',
  'SKILL_APP',
  'PAGE_APP',
  'BROWSER_PAGE',
  'NOTE',
  'CALENDAR_SLOT',
  'TICKET',
  'BROADCAST',
  'NEWS_ARTICLE',
  'FILM',
  'SERIES',
] as const;

export type RegistryItemType = (typeof REGISTRY_ITEM_TYPES)[number];

const KNOWN: ReadonlySet<string> = new Set(REGISTRY_ITEM_TYPES);

/** Whether a value names a kind this version of the web knows. */
export function isRegistryItemType(value: unknown): value is RegistryItemType {
  return typeof value === 'string' && KNOWN.has(value);
}
