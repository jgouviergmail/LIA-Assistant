/**
 * The weather page's reading of the person's place (`GET /briefing/weather`).
 *
 * Read live on each visit: the server reads the conditions and the next hours,
 * and serves the provider's days and the official alerts from its cache.
 */
import { useApiQuery } from '@/hooks/useApiQuery';
import type { WeatherPageResponse } from '@/types/weather-page';

export function useWeatherPage() {
  return useApiQuery<WeatherPageResponse>('/briefing/weather', {
    componentName: 'WeatherPage',
  });
}
