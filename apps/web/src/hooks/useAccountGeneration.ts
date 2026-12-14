'use client';

import { useState } from 'react';

/**
 * The generation of the account a subtree serves, to use as its `key`.
 *
 * It changes when an account the subtree served is LEFT — another account, or
 * none — so nothing one account chose survives it. It never changes when the
 * first account is LEARNT: a subtree mounted before `/auth/me` answered served
 * nobody and holds nothing of anyone, and keying it on the account itself would
 * remount everything below it once the answer lands, replaying every mount
 * effect (the demonstrator's verification page spent its single-use link twice,
 * 2026-12-14).
 *
 * @param accountId - The account now known; null before the first answer or once signed out.
 * @returns The generation, which only grows.
 */
export function useAccountGeneration(accountId: string | null): number {
  const [served, setServed] = useState({ account: accountId, generation: 0 });
  if (served.account === accountId) return served.generation;
  // Adjusted while rendering (React's « storing information from previous
  // renders »), so the key is right on this very render, never a commit late.
  const generation = served.account === null ? served.generation : served.generation + 1;
  setServed({ account: accountId, generation });
  return generation;
}
