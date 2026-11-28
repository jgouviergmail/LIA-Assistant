'use client';

/**
 * The provider's days at the person's place (`GET /briefing/weather/days`), for the agenda.
 *
 * The server bills each reading to the person and records it as the weather page's
 * (owner decision, 2026-11-26), from the days cache every account at the place
 * shares. So the screen asks as little as it can: once a view wants the weather
 * (a Day or Week view showing today or later), the request is LATCHED for the day —
 * switching views never reads again; a new day reads once more, and the screen's
 * Refresh re-reads in place. Account data stays hidden across owner changes
 * (`useApplicationAccountQuery`).
 *
 * Auxiliary information says nothing when it has nothing: a refusal, an error, a
 * failed request or a reading with no day from today on are all `null`. A day is
 * keyed by its date on the place's calendar and drawn on the agenda day of the same
 * date — no hour is converted.
 */
import { useCallback, useMemo, useState } from 'react';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type { RereadOptions } from '@/lib/workbench/types';
import type { WeatherDaysResponse, WeatherPageDay, WeatherPagePlace } from '@/types/weather-page';

/** The weather a calendar draws beside its days. */
export interface CalendarWeather {
  /** The provider's days from today on, by their date ('YYYY-MM-DD'). */
  days: ReadonlyMap<string, WeatherPageDay>;
  /** Where they were read. */
  place: WeatherPagePlace;
}

export interface WeatherDaysState {
  /** The days to draw, or `null` when there is nothing to say. */
  weather: CalendarWeather | null;
  /**
   * Re-reads in place once a view wanted the weather; a failure keeps what is shown.
   * A re-read nobody asked for (a return to the page) leaves the weather alone: the
   * days change slowly, and each reading is billed and recorded.
   */
  refresh: (options?: RereadOptions) => Promise<void>;
}

function weatherOf(answer: WeatherDaysResponse | undefined, today: string): CalendarWeather | null {
  if (answer?.status !== 'ok' || !answer.data) return null;
  const days = new Map(
    answer.data.days.filter(day => day.date_iso >= today).map(day => [day.date_iso, day])
  );
  return days.size > 0 ? { days, place: answer.data.place } : null;
}

/**
 * @param wanted - A view shows a day the weather can describe (today or later).
 * @param today - The agenda's today, in the account's zone ('YYYY-MM-DD').
 * @returns The days to draw and the re-read.
 */
export function useWeatherDays(wanted: boolean, today: string): WeatherDaysState {
  // Once wanted, wanted for the day: a view switch must not cost another reading.
  const [wantedOn, setWantedOn] = useState<string | null>(null);
  if (wanted && wantedOn !== today) setWantedOn(today);
  const enabled = wanted || wantedOn === today;
  const { data, loading, refetchVerified } = useApplicationAccountQuery<WeatherDaysResponse>(
    '/briefing/weather/days',
    'CalendarWeather',
    enabled,
    undefined,
    { refreshOn: [today] }
  );
  const weather = useMemo(() => (loading ? null : weatherOf(data, today)), [loading, data, today]);
  const refresh = useCallback(
    async ({ unasked = false }: RereadOptions = {}) => {
      if (enabled && !unasked) await refetchVerified();
    },
    [enabled, refetchVerified]
  );
  return { weather, refresh };
}
