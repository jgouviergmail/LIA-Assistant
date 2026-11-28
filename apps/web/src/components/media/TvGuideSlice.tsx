'use client';

/**
 * A further slice of the guide's channels, read on its own (`offset`), drawn by
 * the caller so that it lands in the same list or the same grid as the first.
 */

import type { ReactNode } from 'react';
import { useTvGuide, type TvGuideFilters } from '@/hooks/useMedia';
import type { TvChannelSchedule } from '@/types/media';

interface TvGuideSliceProps {
  filters: TvGuideFilters;
  offset: number;
  render: (schedules: TvChannelSchedule[]) => ReactNode;
  placeholder: ReactNode;
  /** The failure and its retry; `retrying`: the read is on its way again. */
  renderFailure: (retry: () => void, retrying: boolean) => ReactNode;
}

export function TvGuideSlice({
  filters,
  offset,
  render,
  placeholder,
  renderFailure,
}: TvGuideSliceProps) {
  const slice = useTvGuide(filters, offset);
  if (slice.error) {
    return <>{renderFailure(() => void slice.refetch(), slice.loading || slice.refreshing)}</>;
  }
  if (slice.loading || !slice.data) return <>{placeholder}</>;
  return <>{render(slice.data.channels)}</>;
}
