'use client';

/**
 * Whether the demonstrator can be offered, for the time a page is on screen.
 *
 * One cookie-less read through `lib/public-demo-link.ts`, abandoned when its owner leaves. While
 * the answer is on its way the state is `checking`; a demonstrator that is off, silent, refused
 * or slow settles on `paused`.
 *
 * What a page costs: ONE `GET /api/v1/product/public-demo-link` per view under
 * `DemoAvailabilityProvider`, whatever the number of consumers (the home page shows its way in
 * twice, the demo page four times). The API reads the demonstrator's `/config` at most once per
 * `DEMO_CAPABILITIES_CACHE_TTL_SECONDS` and worker, a negative answer included
 * (`domains/product/demo_capabilities.py`). A consumer with no provider above it reads alone.
 */

import {
  createContext,
  createElement,
  type ReactNode,
  useContext,
  useEffect,
  useState,
} from 'react';

import type { PublicCapabilities } from '@/lib/demo-capabilities';
import { isDemoOpen, readPublicDemoLink } from '@/lib/public-demo-link';

/** Where the demonstrator stands, as a public page shows it. */
export type DemoAvailabilityState = 'checking' | 'open' | 'paused';

/** The demonstrator as a public page needs it. */
export interface DemoAvailability {
  state: DemoAvailabilityState;
  /** Its address, only while open. */
  url: string | null;
  /** What it publishes, or null when unknown. */
  capabilities: PublicCapabilities | null;
}

const CHECKING: DemoAvailability = { state: 'checking', url: null, capabilities: null };

/** The page's shared read, when a provider holds one. */
const SharedAvailability = createContext<DemoAvailability | null>(null);

/**
 * Read the demonstrator's state once per mount, when asked to.
 *
 * @param enabled - False when a provider already holds the read: no request is made.
 * @returns Its availability; `checking` until the read settles.
 */
function useAvailabilityRead(enabled: boolean): DemoAvailability {
  const [availability, setAvailability] = useState<DemoAvailability>(CHECKING);

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    void readPublicDemoLink(controller.signal).then(link => {
      if (controller.signal.aborted) return;
      setAvailability(
        isDemoOpen(link)
          ? { state: 'open', url: link?.url ?? null, capabilities: link?.capabilities ?? null }
          : { state: 'paused', url: null, capabilities: link?.capabilities ?? null }
      );
    });
    return () => controller.abort();
  }, [enabled]);

  return availability;
}

/**
 * Hold ONE read of the demonstrator for every consumer below.
 *
 * @param props.children - The page (server components may be passed through).
 */
export function DemoAvailabilityProvider({ children }: { children: ReactNode }) {
  const availability = useAvailabilityRead(true);
  return createElement(SharedAvailability.Provider, { value: availability }, children);
}

/**
 * The demonstrator's state: the page's shared read, or a read of its own without a provider.
 *
 * @returns Its availability; `checking` until the read settles.
 */
export function useDemoAvailability(): DemoAvailability {
  const shared = useContext(SharedAvailability);
  const own = useAvailabilityRead(shared === null);
  return shared ?? own;
}
