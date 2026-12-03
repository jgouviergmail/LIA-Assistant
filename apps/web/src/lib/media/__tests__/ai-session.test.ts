/** Storage pressure must never erase the identity of an unresolved paid gesture. */
import { beforeEach, expect, it } from 'vitest';
import { identityKey, keepIdentity, readIdentity } from '../ai-session';

const id = 'a4d49ab7-a025-41e7-9e57-ddd2da0c808f';
beforeEach(() => sessionStorage.clear());

async function fillPending(): Promise<string[]> {
  const keys: string[] = [];
  // Discover the published store's actual bound rather than duplicating its constant.
  for (let index = 0; index < 1024; index += 1) {
    const key = await identityKey('account', 'why', { index });
    try {
      keepIdentity(key, id, false);
      keys.push(key);
    } catch {
      expect(keys.length).toBeGreaterThan(0);
      return keys;
    }
  }
  throw new Error('The identity store did not enforce a finite capacity');
}

it('refuses at capacity, then reclaims only a known settled identity', async () => {
  sessionStorage.setItem('another-feature', 'untouched');
  const keys = await fillPending();
  const next = await identityKey('account', 'why', { index: 'new' });
  expect(() => keepIdentity(next, id, false)).toThrow();
  for (const key of keys) expect(readIdentity(key)).toBe(id);
  keepIdentity(keys[0], id, true);
  keepIdentity(next, id, false);
  expect(readIdentity(keys[0])).toBeNull();
  for (const key of keys.slice(1)) expect(readIdentity(key)).toBe(id);
  expect(readIdentity(next)).toBe(id);
  expect(sessionStorage.getItem('another-feature')).toBe('untouched');
});

it('retains unreadable identities when capacity is exhausted instead of guessing they settled', async () => {
  const keys = await fillPending();
  sessionStorage.setItem(keys[0], '{');
  sessionStorage.setItem(keys[1], 'null');
  sessionStorage.setItem(keys[2], JSON.stringify({ id: 'damaged' }));
  const before = { ...sessionStorage };
  const next = await identityKey('account', 'why', { index: 'new' });
  expect(() => keepIdentity(next, id, false)).toThrow();
  for (const key of keys.slice(0, 3)) expect(() => readIdentity(key)).toThrow();
  expect({ ...sessionStorage }).toEqual(before);
});
