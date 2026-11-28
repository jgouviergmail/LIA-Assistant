import type { AppConfig } from '@/hooks/useAppConfig';
import { capabilityEnabled } from '@/lib/capability-state';

/** New exercises follow the deployment ceiling and the current operator switch. */
export function theatreAvailable(
  config:
    | {
        features?: { theatre_enabled?: boolean };
        capabilities?: AppConfig['capabilities'];
      }
    | null
    | undefined
): boolean {
  return capabilityEnabled(config?.capabilities, 'theatre', config?.features?.theatre_enabled);
}

export function languageQuarterAvailable(
  config:
    | {
        features?: { language_quarter_enabled?: boolean };
        capabilities?: AppConfig['capabilities'];
      }
    | null
    | undefined
): boolean {
  return capabilityEnabled(
    config?.capabilities,
    'language_quarter',
    config?.features?.language_quarter_enabled
  );
}
