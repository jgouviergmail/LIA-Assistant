'use client';

/**
 * useGuideOffer — which of the doors the user guide names are open here.
 *
 * Read from what the dashboard layout already holds (its own read of `/config`
 * and the account's role): a page of the guide asks the server for nothing to
 * know it. While the configuration has not answered, every door reads as open,
 * so the guide never flashes a shorter version of itself.
 */

import { useContext, useMemo } from 'react';

import { offeredDestinations } from '@/components/dashboard/offered-destinations';
import { AppConfigSeedContext } from '@/hooks/useAppConfig';
import { usePassiveSettingsAvailability } from '@/hooks/useSettingsAvailability';
import type { GuidePage } from '@/lib/user-guide/chapters';
import type { GuideOffer } from '@/lib/user-guide/offer';
import { isSectionAvailable, SETTINGS_SEARCH_META } from '@/lib/settings-search';

export function useGuideOffer(): GuideOffer {
  const config = useContext(AppConfigSeedContext);
  const availability = usePassiveSettingsAvailability();
  return useMemo(() => {
    const pages =
      config === null
        ? null
        : new Set<GuidePage>(offeredDestinations(config).map(destination => destination.segment));
    return {
      page: page => pages === null || pages.has(page),
      setting: token => isSectionAvailable(SETTINGS_SEARCH_META[token].gate, availability),
    };
  }, [config, availability]);
}
