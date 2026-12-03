'use client';

/**
 * A layout choice kept on the DEVICE (how a list is laid out here), never on the account:
 * the same person may want rows on a phone and a grid on a desk.
 *
 * Kept in `localStorage`, every access wrapped (a private window or blocked site data
 * throw): refused, the choice still holds for the page. Read through `useSyncExternalStore`,
 * so a change here or in another tab redraws every screen that reads it. An unknown stored
 * value is the fallback, never an error.
 */

import { useCallback, useSyncExternalStore } from 'react';

/** Dispatched on `window` after every change made in this tab. */
const CHANGED = 'lia:device-choice';
/** What a refused storage could not keep, for this page's life. */
const memory = new Map<string, string>();

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key) ?? memory.get(key) ?? null;
  } catch {
    return memory.get(key) ?? null;
  }
}

export function useDeviceChoice<T extends string>(
  key: string,
  values: readonly T[],
  fallback: T
): [T, (value: T) => void] {
  const subscribe = useCallback(
    (onChange: () => void) => {
      const onStorage = (event: StorageEvent) => {
        if (event.key === key) onChange();
      };
      window.addEventListener(CHANGED, onChange);
      window.addEventListener('storage', onStorage);
      return () => {
        window.removeEventListener(CHANGED, onChange);
        window.removeEventListener('storage', onStorage);
      };
    },
    [key]
  );
  const stored = useSyncExternalStore(
    subscribe,
    () => read(key),
    () => null
  );
  const choose = useCallback(
    (value: T) => {
      memory.set(key, value);
      try {
        window.localStorage.setItem(key, value);
      } catch {
        // Storage unavailable: the page keeps the choice.
      }
      window.dispatchEvent(new Event(CHANGED));
    },
    [key]
  );
  return [values.find(value => value === stored) ?? fallback, choose];
}
