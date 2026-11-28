'use client';

/**
 * useAdoptedValue — a field's value follows the server's, unless the person is changing it.
 *
 * A form re-read after a save, or after a change made elsewhere, must never take away the words
 * a person is typing (owner rule 2026-11-26: a refresh is transparent). The local value adopts a
 * NEW server value only while it still holds the one adopted before — untouched; once the
 * person changed it, it stays theirs until it equals what the server says again. Derived during
 * render, never in an effect, so no frame shows the stale value against the new one.
 */
import { useState } from 'react';

/**
 * @param server - The value the server holds now.
 * @returns The field's value and its setter, as `useState` gives them.
 */
export function useAdoptedValue<T>(server: T): [T, (value: T) => void] {
  const [local, setLocal] = useState(server);
  const [adopted, setAdopted] = useState(server);
  if (!Object.is(server, adopted)) {
    setAdopted(server);
    if (Object.is(local, adopted)) setLocal(server);
  }
  return [local, setLocal];
}
