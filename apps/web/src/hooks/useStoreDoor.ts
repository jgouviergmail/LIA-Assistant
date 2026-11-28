'use client';

import { useCallback } from 'react';
import { useApiMutation } from './useApiMutation';

/** What a door did: done (with its answer, absent for a bodiless one) or not. */
export type DoorAnswer<T> = { ok: true; value: T | undefined } | { ok: false };

/** The learning store is private: no shared cache ever holds a profile or a notebook. */
const PRIVATE = { cache: 'no-store' as const };

/**
 * One write door of the private learning store (ADR-396). It never throws: it answers whether the
 * write went through, keeps a refusal for the screen to say (`refusal`, read through
 * `languageRefusalKey`), and reads the store again either way, since a refused change most often
 * met one made elsewhere. A bodiless success (a 204) is still a success.
 *
 * @param method - The HTTP method of the door.
 * @param componentName - The name the client logs a failure under.
 * @param reread - What to read again once the write is answered.
 * @returns The door, its refusal and whether it is busy.
 */
export function useStoreDoor<TData, TResponse>(
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  componentName: string,
  reread: () => Promise<unknown>
) {
  const door = useApiMutation<TData, TResponse>({
    method,
    componentName,
    retainResponse: false,
    config: PRIVATE,
  });
  const { mutate, reset } = door;
  const send = useCallback(
    async (endpoint: string, data: TData): Promise<DoorAnswer<TResponse>> => {
      try {
        return { ok: true, value: await mutate(endpoint, data) };
      } catch {
        return { ok: false };
      } finally {
        await reread();
      }
    },
    [mutate, reread]
  );
  return { send, forget: reset, refusal: door.error, busy: door.loading };
}
