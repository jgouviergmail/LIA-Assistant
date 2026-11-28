'use client';

/**
 * `/dashboard/weather` — the person's place, read in full.
 *
 * A thin route shell: the body lives in `WeatherPage`, testable without a router.
 */

import { FeatureErrorBoundary } from '@/components/errors';
import { WeatherPage } from '@/components/weather/WeatherPage';
import { useLanguageParam } from '@/hooks/useLanguageParam';

export default function WeatherRoute({ params }: { params: Promise<{ lng: string }> }) {
  const lng = useLanguageParam(params);
  return (
    <FeatureErrorBoundary feature="weather">
      <WeatherPage lng={lng} />
    </FeatureErrorBoundary>
  );
}
