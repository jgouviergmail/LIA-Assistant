/** A display-only clock: no browser instant can write or extend the SQL deadline. */
import type { FocusDuration, FocusInterval } from '@/types/focus';

export interface FocusClockAnchor {
  server: number;
  monotonic: number;
}
export function focusInstant(anchor: FocusClockAnchor, monotonicNow: number): number {
  return anchor.server + Math.max(0, monotonicNow - anchor.monotonic);
}
/**
 * Whether a session holds the account's ONE open clock (owner rule 2026-11-19):
 * a prepared or running one does; a paused one waits beside a new session and
 * never blocks one. The server holds the same rule (`OPEN_CLOCK_PHASES`).
 */
export function holdsOpenClock(interval: FocusInterval | null | undefined): boolean {
  return interval?.phase === 'prepared' || interval?.phase === 'active';
}

export function remainingSeconds(deadline: string, now: number): number {
  return Math.max(0, Math.ceil((Date.parse(deadline) - now) / 1000));
}

/** A paused clock is anchored to its persisted pause instant, never the viewing time. */
export function intervalRemainingSeconds(interval: FocusInterval, now: number): number {
  if (!interval.deadline_at) return interval.duration_seconds;
  const instant =
    interval.phase === 'paused' && interval.paused_at ? Date.parse(interval.paused_at) : now;
  return remainingSeconds(interval.deadline_at, instant);
}

export function formatFocusTime(seconds: number): string {
  return `${Math.floor(seconds / 60)
    .toString()
    .padStart(2, '0')}:${(seconds % 60).toString().padStart(2, '0')}`;
}

/** Continue only the server-measured active segment, bounded by its real deadline. */
export function intervalDuration(
  interval: FocusInterval,
  serverNow: string,
  now: number
): FocusDuration | null {
  const duration = interval.duration;
  if (!duration || interval.phase !== 'active' || !interval.deadline_at) return duration;
  const elapsed = Math.max(
    0,
    (Math.min(now, Date.parse(interval.deadline_at)) - Date.parse(serverNow)) / 1000
  );
  return {
    ...duration,
    elapsed_seconds: Math.min(duration.planned_seconds, duration.elapsed_seconds + elapsed),
  };
}

/** Use locale-native units and retain seconds rather than rounding work up to a minute. */
export function formatFocusDuration(seconds: number, locale: string): string {
  const whole = Math.floor(Math.max(0, seconds));
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  const unit = (value: number, name: 'minute' | 'second') =>
    new Intl.NumberFormat(locale, { style: 'unit', unit: name, unitDisplay: 'short' }).format(
      value
    );
  return [minutes ? unit(minutes, 'minute') : '', rest || !minutes ? unit(rest, 'second') : '']
    .filter(Boolean)
    .join(' ');
}
