/**
 * Reading the registry items the stream and the history hand the web (native semantics lot 7).
 *
 * The web merged every item behind a type assertion: a kind it did not declare (fifteen of
 * the API's twenty-nine, `BROADCAST` and `FILM` among them) or a malformed entry went into
 * the registry as if it were known. Items are now read against the one declaration of the
 * vocabulary (`lib/registry-items.ts`): a known kind is kept as sent, a kind a newer API
 * names is set aside and counted — nothing can bind to it — and what is not an item at all
 * is dropped and counted.
 */

import { describe, expect, it } from 'vitest';

import { decodeRegistryItems } from '../registry-decode';
import { REGISTRY_ITEM_TYPES } from '../registry-items';

const META = { source: 'tmdb', domain: 'media', timestamp: '2026-11-30T09:00:00Z' };

describe('decodeRegistryItems', () => {
  it('keeps every kind the API names, BROADCAST and FILM included, as sent', () => {
    const raw = Object.fromEntries(
      REGISTRY_ITEM_TYPES.map(kind => [
        `${kind.toLowerCase()}_1`,
        { id: `${kind.toLowerCase()}_1`, type: kind, payload: { title: kind }, meta: META },
      ])
    );

    const decoded = decodeRegistryItems(raw);

    expect(Object.keys(decoded.items)).toHaveLength(REGISTRY_ITEM_TYPES.length);
    expect(decoded.items.broadcast_1).toEqual(raw.broadcast_1);
    expect(decoded.items.film_1).toEqual(raw.film_1);
    expect(decoded.unknownKinds).toEqual([]);
    expect(decoded.malformed).toBe(0);
  });

  it('sets a kind a newer API names aside, counted once, never bound', () => {
    const decoded = decodeRegistryItems({
      film_1: { id: 'film_1', type: 'FILM', payload: { title: 'Alien' }, meta: META },
      future_1: { id: 'future_1', type: 'HOLOGRAM', payload: { title: 'x' }, meta: META },
      future_2: { id: 'future_2', type: 'HOLOGRAM', payload: { title: 'y' }, meta: META },
    });

    expect(Object.keys(decoded.items)).toEqual(['film_1']);
    expect(decoded.unknownKinds).toEqual(['HOLOGRAM']);
    expect(decoded.malformed).toBe(0);
  });

  it('drops what is not an item at all, and counts it', () => {
    const decoded = decodeRegistryItems({
      no_kind: { id: 'no_kind', payload: {}, meta: META },
      no_payload: { id: 'no_payload', type: 'FILM', meta: META },
      list_payload: { id: 'list_payload', type: 'FILM', payload: ['a'], meta: META },
      not_an_object: 'FILM',
      kept: { id: 'kept', type: 'TICKET', payload: { title: 'T' }, meta: META },
    });

    expect(Object.keys(decoded.items)).toEqual(['kept']);
    expect(decoded.malformed).toBe(4);
  });

  it('reads an old message: no meta, no id, the entry keyed by its id', () => {
    const decoded = decodeRegistryItems({
      skill_app_a: { type: 'SKILL_APP', payload: { skill_name: 'map' } },
    });

    expect(decoded.items.skill_app_a).toEqual({
      id: 'skill_app_a',
      type: 'SKILL_APP',
      payload: { skill_name: 'map' },
    });
  });

  it('keeps a meta only when it carries its source and its instant', () => {
    const decoded = decodeRegistryItems({
      a: { id: 'a', type: 'FILM', payload: {}, meta: { domain: 'media' } },
      b: { id: 'b', type: 'FILM', payload: {}, meta: META },
    });

    expect(decoded.items.a).not.toHaveProperty('meta');
    expect(decoded.items.b.meta).toEqual(META);
  });

  it('answers nothing for what is not a map of items', () => {
    for (const raw of [undefined, null, 'items', 3, ['FILM']]) {
      expect(decodeRegistryItems(raw)).toEqual({ items: {}, unknownKinds: [], malformed: 0 });
    }
  });
});
