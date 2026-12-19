/**
 * Whether the feed is offered now: one verdict for the header destination, the « Fil » page and
 * its settings section (ADR-422).
 *
 * The operator's switch decides when the configuration carries the capability map, the
 * deployment ceiling otherwise (`capabilityEnabled`); an unknown configuration offers nothing,
 * so the destination never flashes in before `/config` answers.
 */
import type { AppConfig } from '@/hooks/useAppConfig';
import { capabilityEnabled } from '@/lib/capability-state';

interface FeedConfig {
  features?: { feed_enabled?: boolean };
  capabilities?: AppConfig['capabilities'];
}

/**
 * @param config - The app configuration (`useAppConfig().config`), possibly not loaded.
 * @returns Whether the feed is offered.
 */
export function feedAvailable(config: FeedConfig | null | undefined): boolean {
  return capabilityEnabled(config?.capabilities, 'feed', config?.features?.feed_enabled);
}
