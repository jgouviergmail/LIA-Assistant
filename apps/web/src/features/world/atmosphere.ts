/** Native civil/solar/weather semantics, anchored to server time instead of device time. */
import {
  companionEnvironmentSchema,
  dayPhaseAt,
  weatherFlagsAt,
  type CompanionEnvironment,
  type DayPhase,
} from '@/components/eyes/environment';
import { z } from '@/lib/zod';

export interface WorldEnvironmentAnchor {
  context: CompanionEnvironment;
  serverTime: number;
  receivedAt: number;
}
export interface Atmosphere {
  sunny?: boolean;
  phase: DayPhase | 'unknown';
  weather: 'neutral' | 'rain' | 'snow' | 'fog';
  time: number | null;
  timezone: string | null;
}
export const NEUTRAL_ATMOSPHERE: Atmosphere = Object.freeze({
  phase: 'unknown',
  weather: 'neutral',
  time: null,
  timezone: null,
});

/**
 * The world's environment answer: the companion's, anchored to the server's clock. Its reader
 * decodes through it where the answer arrives (`useWorldEnvironment`), so a refusal is said.
 */
export const worldEnvironmentSchema = companionEnvironmentSchema.extend({
  server_time: z.number().finite().nonnegative(),
});
export type WorldEnvironmentAnswer = z.infer<typeof worldEnvironmentSchema>;

/**
 * The anchor an environment answer gives, once the door has read it.
 *
 * @param value - The answer, as its schema shaped it.
 * @param receivedAt - When it arrived, on the page's monotonic clock.
 * @returns The anchored environment, or null when the arrival time is unknown.
 */
export function readWorldEnvironment(
  value: WorldEnvironmentAnswer,
  receivedAt: number
): WorldEnvironmentAnchor | null {
  if (!Number.isFinite(receivedAt)) return null;
  const { server_time: serverTime, ...context } = value;
  return { context, serverTime: serverTime * 1000, receivedAt };
}
export function atmosphereAt(anchor: WorldEnvironmentAnchor | null, now: number): Atmosphere {
  if (!anchor || !Number.isFinite(now) || now - anchor.receivedAt > 30 * 60_000)
    return NEUTRAL_ATMOSPHERE;
  const time = anchor.serverTime + Math.max(0, now - anchor.receivedAt);
  const flags = weatherFlagsAt(anchor.context, time);
  const weather =
    flags.includes('rain') || flags.includes('storm')
      ? 'rain'
      : flags.includes('snow')
        ? 'snow'
        : flags.includes('fog')
          ? 'fog'
          : 'neutral';
  return {
    sunny:
      anchor.context.weather?.condition_code === 'Clear' &&
      time >= Date.parse(anchor.context.weather.observed_at) &&
      time < Date.parse(anchor.context.weather.expires_at),
    // The world's night falls at the sunset the companion's does (ADR-294, 2026-12-11).
    phase: dayPhaseAt(time, anchor.context.timezone, anchor.context.sun),
    weather,
    time,
    timezone: anchor.context.timezone,
  };
}
