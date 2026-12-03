/**
 * Read the registry items the web receives, at the two doors that receive them.
 *
 * The live stream (`registry_update`, `lib/sse-handlers/handlers.ts`) and the history
 * (`message_metadata.widgets`, `lib/message-widgets.ts`) used to hand the registry whatever
 * they were given, behind a type assertion. Native semantics lot 7 reads each entry against
 * the one declaration of the vocabulary (`lib/registry-items.ts`):
 *
 * - a kind the API names is kept as sent;
 * - a kind this version does not know (a newer API) is set aside and counted: no widget
 *   binds to data whose shape nobody here has checked, and the message's own words, which
 *   the server renders, are untouched;
 * - what is not an item at all (no kind, no payload object) is dropped and counted.
 *
 * Pure: the doors decide what to say about what was set aside.
 */

import { isRegistryItemType } from '@/lib/registry-items';
import type { RegistryItem, RegistryItemMeta } from '@/types/chat';

/** What a door received, read. */
export interface DecodedRegistry {
  /** The items of a known kind, keyed as received. */
  items: Record<string, RegistryItem>;
  /** The kinds a newer API names that this version does not, each once. */
  unknownKinds: string[];
  /** The entries that are not an item at all. */
  malformed: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** A meta carrying its source and its instant, its optional facts kept when well typed. */
function readMeta(value: unknown): RegistryItemMeta | undefined {
  if (!isRecord(value)) return undefined;
  const { source, timestamp, domain, tool_name, step_id, ttl_seconds } = value;
  if (typeof source !== 'string' || typeof timestamp !== 'string') return undefined;
  return {
    source,
    timestamp,
    ...(typeof domain === 'string' ? { domain } : {}),
    ...(typeof tool_name === 'string' ? { tool_name } : {}),
    ...(typeof step_id === 'string' ? { step_id } : {}),
    ...(typeof ttl_seconds === 'number' ? { ttl_seconds } : {}),
  };
}

/**
 * Read a map of registry items.
 *
 * @param raw - What the stream's `items` or a message's `widgets` held.
 * @returns The known items, the unknown kinds and the count of malformed entries.
 */
export function decodeRegistryItems(raw: unknown): DecodedRegistry {
  const decoded: DecodedRegistry = { items: {}, unknownKinds: [], malformed: 0 };
  if (!isRecord(raw)) return decoded;
  for (const [key, entry] of Object.entries(raw)) {
    if (!isRecord(entry) || typeof entry.type !== 'string' || !isRecord(entry.payload)) {
      decoded.malformed += 1;
      continue;
    }
    if (!isRegistryItemType(entry.type)) {
      if (!decoded.unknownKinds.includes(entry.type)) decoded.unknownKinds.push(entry.type);
      continue;
    }
    const meta = readMeta(entry.meta);
    decoded.items[key] = {
      id: typeof entry.id === 'string' ? entry.id : key,
      type: entry.type,
      payload: entry.payload,
      ...(meta ? { meta } : {}),
    };
  }
  return decoded;
}
