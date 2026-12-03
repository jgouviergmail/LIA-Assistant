/** News records are mounted independently from either spending switch. */
import {
  capabilityAvailable,
  capabilityPublished,
  type CapabilityConfig,
} from '@/lib/capability-availability';

export function newsAvailable(config: CapabilityConfig | null | undefined): boolean {
  return capabilityAvailable(config, 'news');
}
export function newsAiAvailable(config: CapabilityConfig | null | undefined): boolean {
  return capabilityAvailable(config, 'news') && capabilityAvailable(config, 'news_ai');
}
/** A published flag, including false, identifies an API with the passive record routes. */
export function newsRecordsAvailable(config: CapabilityConfig | null | undefined): boolean {
  return capabilityPublished(config, 'news');
}

export function newsAiRecordsAvailable(config: CapabilityConfig | null | undefined): boolean {
  return newsRecordsAvailable(config) && capabilityPublished(config, 'news_ai');
}
