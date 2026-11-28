/**
 * Whether the Media section is offered now: one verdict for the header destination,
 * the « Média » page and its settings section.
 *
 * The operator's switch decides when the configuration carries the capability map,
 * the deployment ceiling otherwise (`capabilityEnabled`); an unknown configuration
 * offers nothing, so the destination never flashes in before `/config` answers.
 */
import type { AppConfig } from '@/hooks/useAppConfig';
import { capabilityEnabled } from '@/lib/capability-state';

interface MediaConfig {
  features?: { media_enabled?: boolean; media_ai_enabled?: boolean };
  capabilities?: AppConfig['capabilities'];
}

/**
 * @param config - The app configuration (`useAppConfig().config`), possibly not loaded.
 * @returns Whether the Media section is offered.
 */
export function mediaAvailable(config: MediaConfig | null | undefined): boolean {
  return capabilityEnabled(config?.capabilities, 'media', config?.features?.media_enabled);
}

/**
 * Whether the deployment mounts the Media section at all, whatever the operator's
 * switch says: the settings show the person's choices — a RECORD — under that switch
 * (ADR-280), their changes closed.
 *
 * @param config - The app configuration, possibly not loaded.
 * @returns Whether the deployment mounts the section.
 */
export function mediaMounted(config: MediaConfig | null | undefined): boolean {
  return config?.features?.media_enabled === true;
}

/**
 * Whether the section's AI is offered now: the section itself, AND its own switch. Off,
 * the page draws none of its AI controls — tonight's picks, the search in plain words,
 * « why watch it » and the translations — and no click can ask a model.
 *
 * @param config - The app configuration, possibly not loaded.
 * @returns Whether the AI controls are drawn.
 */
export function mediaAiAvailable(config: MediaConfig | null | undefined): boolean {
  return (
    mediaAvailable(config) &&
    capabilityEnabled(config?.capabilities, 'media_ai', config?.features?.media_ai_enabled)
  );
}
