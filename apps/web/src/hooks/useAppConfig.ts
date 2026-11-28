/**
 * Hook for fetching app-level configuration from the backend.
 *
 * Fetches `/api/v1/config` which returns feature flags, rate limits,
 * i18n settings, etc. The endpoint is public: a reader never needs to wait for
 * the session to ask.
 *
 * A component starts from the dashboard layout's last read when it is mounted
 * under it (`AppConfigSeedContext`), then reads its own: a page reached by a
 * navigation renders its gated parts at once — the home page's radio card used
 * to land a round trip after the page and push « My dashboard » down — and is
 * never staler than its own read.
 *
 * Phase: evolution F4 — File Attachments & Vision Analysis
 * Created: 2026-03-09
 */

import { createContext, useContext } from 'react';

import { useApiQuery } from '@/hooks/useApiQuery';
import type { AppConfig } from '@/types/app-config';

export type { AppConfig } from '@/types/app-config';

/** The dashboard layout's last read of the configuration, the one its pages start from. */
export const AppConfigSeedContext = createContext<AppConfig | null>(null);

/**
 * Fetch the application configuration from the backend.
 *
 * @param enabled - Whether to fetch (default: true). Pass false to skip.
 * @returns `{ config, loading, error }`
 */
export function useAppConfig(enabled = true) {
  const seed = useContext(AppConfigSeedContext);
  const { data, loading, error } = useApiQuery<AppConfig>('/config', {
    componentName: 'useAppConfig',
    enabled,
    initialData: seed ?? undefined,
  });

  return { config: data ?? null, loading, error };
}
