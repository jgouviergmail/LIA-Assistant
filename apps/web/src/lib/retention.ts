/**
 * A private record's deadline, as the server publishes it.
 *
 * Focus sessions and Theatre rehearsals are kept until their owner deletes them
 * (owner rule 2026-11-18): such a record publishes NO deadline (`null`). A
 * deployment may still promise a shorter life, and then the record states the
 * instant it lapses. One reader, so no screen reads `null` as « already gone ».
 */

/** Whether a record is still readable at `now` (milliseconds since the epoch). */
export function stillReadable(expiresAt: string | null, now: number): boolean {
  return expiresAt === null || Date.parse(expiresAt) > now;
}
