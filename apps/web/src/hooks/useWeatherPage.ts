/**
 * The weather page's reading of the person's place (`GET /briefing/weather`).
 *
 * Read live on each visit: the server reads the conditions and the next hours,
 * and serves the provider's days and the official alerts from its cache.
 *
 * Where the browser is, when its geolocation is on, goes with the read (owner
 * 2026-12-14, as a chat turn does): rounded to `WEATHER_LIVE_POSITION_DECIMALS`,
 * read for that read alone and never stored — with no home and nothing
 * remembered, the page still reads where the person is. The read follows the
 * rounded point: a new reading when the person moved, none for a wandering GPS.
 * An opening reads ONCE: the read waits for the geolocation hook's start-up, which,
 * the geolocation on and granted with no position cached, ends on the browser's
 * answer (a position or a failure; the browser bounds the wait) — rather than reading
 * a stored place, then the live one. Off, not granted, refused or unsupported, the
 * start-up asks nothing and the page reads at once, without a position. A later
 * request of the hook (a retry, a return to the foreground) never reopens it: the
 * reading on screen stays, and is read again only for a position that moved.
 *
 * A reading that found no place is read again once the browser's position reaches
 * the server (`locations`, announced by `useLastKnownLocationSync`): back after the
 * position's freshness lapsed, the page reads before the position is sent (owner
 * check, 2026-12-14). A reading that found a place is not read again for a position
 * sent: its refresh is the person's.
 */
import { useApiQuery } from '@/hooks/useApiQuery';
import { useApplicationResourceSync } from '@/hooks/useApplicationResourceSync';
import { useAuth } from '@/hooks/useAuth';
import { useGeolocation } from '@/hooks/useGeolocation';
import { WEATHER_LIVE_POSITION_DECIMALS } from '@/lib/constants';
import { ERROR_CODE_LOCATION_NOT_CONFIGURED } from '@/types/briefing';
import type { WeatherPageResponse } from '@/types/weather-page';

const SCALE = 10 ** WEATHER_LIVE_POSITION_DECIMALS;

/** A coordinate rounded to the point the page reads. */
function rounded(value: number): number {
  return Math.round(value * SCALE) / SCALE;
}

export function useWeatherPage() {
  const { coordinates, isEnabled, initialized } = useGeolocation();
  const live =
    isEnabled && coordinates
      ? { lat: rounded(coordinates.lat), lon: rounded(coordinates.lon) }
      : undefined;
  const waiting = !initialized;
  const query = useApiQuery<WeatherPageResponse>('/briefing/weather', {
    componentName: 'WeatherPage',
    params: live,
    enabled: !waiting,
  });
  const { user } = useAuth();
  const foundNoPlace =
    query.data?.status === 'not_configured' &&
    query.data.error_code === ERROR_CODE_LOCATION_NOT_CONFIGURED;
  useApplicationResourceSync(foundNoPlace ? user?.id : undefined, 'locations', query.refetch);
  // Waiting for the position is the first load: the page draws its skeleton, never a failure.
  return waiting ? { ...query, loading: true } : query;
}
