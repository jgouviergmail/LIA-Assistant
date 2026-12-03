'use client';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type { UsageToday } from '@/types/usage';

/** The sections that publish their day: each serves `/{section}/usage/today`. */
export type UsageSection = 'news' | 'media';

/**
 * What a section's model work cost the account today. A passive record: read when its
 * block is mounted, read again when the reader opens it (`refetch`), never polled.
 */
export function useUsageToday(section: UsageSection, enabled: boolean) {
  return useApplicationAccountQuery<UsageToday>(`/${section}/usage/today`, 'UsageToday', enabled);
}
