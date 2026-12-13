/**
 * Whether the browser is mounted on this instance (ADR-059), read through ONE door
 * (`capability-flags.guard.test.ts`): the sign-ins the person kept per site are a RECORD,
 * listed whenever the browser is mounted, whatever the takeover switch says (ADR-403, ADR-280).
 */

import type { AppConfig } from '@/types/app-config';

/** The browser's deployment flag, as `/config` publishes it. */
export function browserMounted(config: AppConfig | null | undefined): boolean {
  return config?.features?.browser_enabled === true;
}
