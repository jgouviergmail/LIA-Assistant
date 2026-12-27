/**
 * The ONE door to the demonstrator's state, for every public page that offers it.
 *
 * `GET /api/v1/product/public-demo-link` says whether an operator switched the
 * demonstrator's link on, where it points, and what the demonstrator itself
 * publishes (`capabilities`, relayed server-side; `null` when it did not answer).
 * The home page's « Voir LIA en action » and the demo page both read it here.
 *
 * Read WITHOUT any cookie, on purpose: `apiClient` forces `credentials: 'include'`
 * by BFF contract, and these pages promise that no connected account is involved
 * (the showroom's zero-API oracle allows this one cookie-less public read,
 * `e2e/smoke/public-demo-showroom.spec.ts`).
 *
 * A demonstrator is OPEN only when it is switched on, addressed AND answering:
 * a link to an instance that does not answer would be a dead end. Everything
 * else — off, silent, refused, slow — reads as paused (owner, 2026-12-20).
 */

import { type PublicCapabilities, readPublicCapabilities } from '@/lib/demo-capabilities';

/** The anonymous endpoint, relative to the API origin. */
export const PUBLIC_DEMO_LINK_ENDPOINT = '/api/v1/product/public-demo-link';

/** How long a public page waits for the answer before reading the demo as paused. */
export const PUBLIC_DEMO_LINK_TIMEOUT_MS = 5_000;

/** What the endpoint says, narrowed. */
export interface PublicDemoLink {
  enabled: boolean;
  url: string | null;
  /** What the demonstrator publishes, or null when it did not answer. */
  capabilities: PublicCapabilities | null;
}

/**
 * Read the demonstrator's state, or null when it cannot be read.
 *
 * @param signal - The caller's lifetime: aborting it abandons the read.
 * @param timeoutMs - How long to wait before giving up.
 * @returns The narrowed answer, or null on any failure, refusal or timeout.
 */
export async function readPublicDemoLink(
  signal: AbortSignal,
  timeoutMs: number = PUBLIC_DEMO_LINK_TIMEOUT_MS
): Promise<PublicDemoLink | null> {
  try {
    const response = await fetch(
      `${process.env.NEXT_PUBLIC_API_URL || ''}${PUBLIC_DEMO_LINK_ENDPOINT}`,
      {
        credentials: 'omit',
        signal: AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]),
      }
    );
    if (!response.ok) return null;
    const body: unknown = await response.json();
    if (typeof body !== 'object' || body === null) return null;
    const { enabled, url, capabilities } = body as Record<string, unknown>;
    return {
      enabled: enabled === true,
      url: typeof url === 'string' && url.length > 0 ? url : null,
      capabilities: readPublicCapabilities(capabilities),
    };
  } catch {
    // Network failure, timeout, abort, unreadable body: the state is unknown, and an
    // unknown demonstrator is never offered as open.
    return null;
  }
}

/**
 * Whether a public page may send a visitor to the demonstrator.
 *
 * @param link - What `readPublicDemoLink` answered.
 * @returns True only when switched on, addressed and answering.
 */
export function isDemoOpen(link: PublicDemoLink | null): boolean {
  return (
    link !== null &&
    link.enabled &&
    link.url !== null &&
    link.url !== '' &&
    link.capabilities !== null
  );
}
