/**
 * Does this page still run the build its server serves?
 *
 * A tab left open across a deployment keeps the bundle it was loaded with. Next
 * reloads it at its next navigation, but a page that only talks to the API (the
 * chat, an open settings section) goes on reading a newer server's answers with
 * an older page's schemas, and what it refuses then is a defect of neither build.
 *
 * The page asks its own server which build it serves. Another one makes it stale
 * for good (only a reload changes that) and whoever listens is told; anything
 * short of that proof (an unstamped side, an unreadable or absent answer) is
 * « unknown », and unknown is never stale.
 */
import { readPublicUiJson } from '@/lib/api-client';
import { buildStampOf, THIS_BUILD } from '@/lib/build-stamp';
import { logger } from '@/lib/logger';

/** How long a verdict other than « stale » is trusted, unless a caller asks for a newer one. */
export const VERDICT_TRUST_MS = 60_000;

/** The question is a few bytes to the page's own origin: it never holds a report for long. */
const QUESTION_TIMEOUT_MS = 5_000;

let stale = false;
let answeredAt = Number.NEGATIVE_INFINITY;
let asking: Promise<boolean> | null = null;
const listeners = new Set<() => void>();

function servedBuildOf(answer: unknown): string | null {
  if (!answer || typeof answer !== 'object' || !('build' in answer)) return null;
  return buildStampOf(answer.build);
}

async function ask(): Promise<boolean> {
  let served: string | null = null;
  try {
    served = servedBuildOf(
      await readPublicUiJson<unknown>('/api/build-stamp', { timeout: QUESTION_TIMEOUT_MS })
    );
  } catch {
    // A server that does not answer proves nothing about the build it serves.
  }
  if (served === null || served === THIS_BUILD) {
    answeredAt = Date.now();
    return false;
  }
  stale = true;
  remindStalePage();
  return true;
}

/**
 * Tell every listener again that this page is stale; nothing while it is not known to be.
 *
 * The person may have closed the notice: an answer the page then refuses for that
 * very reason says it again. A listener's failure is its own and costs neither the
 * verdict nor the others.
 */
export function remindStalePage(): void {
  if (!stale) return;
  for (const listener of [...listeners]) {
    try {
      listener();
    } catch (error) {
      logger.warn('A stale-page listener failed', {
        component: 'page-freshness',
        errorType: error instanceof Error ? error.name : typeof error,
      });
    }
  }
}

/**
 * Whether this page runs another build than its server serves.
 *
 * @param maxAgeMs - How old a verdict other than « stale » the caller accepts
 *   before the server is asked again.
 * @returns True once another build was seen, and from then on without asking;
 *   false while the builds match or nothing proves otherwise. Never rejects.
 */
export function checkPageFreshness(maxAgeMs: number = VERDICT_TRUST_MS): Promise<boolean> {
  if (stale || THIS_BUILD === null) return Promise.resolve(stale);
  if (Date.now() - answeredAt < maxAgeMs) return Promise.resolve(false);
  asking ??= ask().finally(() => {
    asking = null;
  });
  return asking;
}

/**
 * Be told when this page is known to be stale, at once when it already is.
 *
 * @param listener - What to do then.
 * @returns How to stop listening.
 */
export function onStalePage(listener: () => void): () => void {
  listeners.add(listener);
  if (stale) listener();
  return () => {
    listeners.delete(listener);
  };
}

/** Load the build the server serves: the one way a stale page becomes fresh. */
export function reloadPage(): void {
  window.location.reload();
}
