/**
 * A single-use secret — an e-mail verification token, a native sign-in code —
 * is spent ONCE per page lifetime, whatever React mounts.
 *
 * A page that spends one from a mount effect cannot keep that memory in a ref:
 * a remount is a new instance with a new ref, and the second request is refused
 * by the server, which the remounted page then shows over a success (the
 * demonstrator's verification page, 2026-12-14). Here a remount, a replayed
 * effect or a second instance joins the request already made and reads its
 * explicit result, success or refusal; a reload, the person's own act, starts
 * afresh. Held in memory only, never persisted.
 */

/** Sends `request` once per secret and hands every caller the same promise. */
export type SingleUseSpender<T> = (secret: string, request: () => Promise<T>) => Promise<T>;

/**
 * Create the spender of one kind of secret, at module scope.
 *
 * @returns The spender; a request that throws before its promise exists is
 *   spent all the same, kept as a refusal.
 */
export function singleUseSpender<T>(): SingleUseSpender<T> {
  const spent = new Map<string, Promise<T>>();
  return (secret, request) => {
    const known = spent.get(secret);
    if (known) return known;
    const pending = new Promise<T>(resolve => resolve(request()));
    spent.set(secret, pending);
    return pending;
  };
}
