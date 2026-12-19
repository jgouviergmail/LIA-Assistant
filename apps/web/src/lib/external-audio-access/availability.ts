/**
 * Whether the deployment offers External access (Audio Direct), and whether a key may be made now.
 *
 * The section exists where the server publishes `external_access_audio_direct_enabled`: its one
 * predicate already composes its own flag, Live and the external-access ceiling (spec 2026-12-15
 * § 5.1), so nothing here recomposes them. Making or rotating a key also asks the operator's
 * external-access switch; a closed switch keeps the keys listed and revocable (ADR-280).
 */
import type { AppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable } from '@/lib/capability-availability';

/**
 * @param config - The app configuration, possibly not loaded.
 * @returns Whether the deployment offers Audio Direct, so the section shows.
 */
export function externalAudioAccessMounted(config: AppConfig | null | undefined): boolean {
  return config?.features?.external_access_audio_direct_enabled === true;
}

/**
 * @param config - The app configuration, possibly not loaded.
 * @returns Whether a key may be made or given a new secret now.
 */
export function externalAudioAccessActsOpen(config: AppConfig | null | undefined): boolean {
  return externalAudioAccessMounted(config) && capabilityAvailable(config, 'external_access');
}
