/**
 * Pure helpers for the recurring-routines studio.
 *
 * Lives in `lib/` rather than beside the section component: a settings section
 * file must export exactly ONE component (asserted by
 * `settings-sections.test.ts`, which parses those files to check the
 * deep-link table), so a helper worth testing on its own belongs here.
 */

import type {
  ConditionConfig,
  ConditionType,
  ScheduledAction,
  ScheduledActionWeekCell,
  ScheduledActionWeekResponse,
  ScheduledActionWeekSlot,
  WeatherConditionRule,
} from '@/hooks/useScheduledActions';
import { SCHEDULED_ACTION_TITLE_MAX_LENGTH } from '@/lib/constants';
import type { TextTranslator } from '@/i18n/types';

/**
 * Whether a routine runs on the system's checks rather than a schedule (ADR-322).
 *
 * @param action - The routine, or the little of it the answer depends on.
 */
export function isConditionRoutine(action: Pick<ScheduledAction, 'trigger_kind'>): boolean {
  return action.trigger_kind === 'condition';
}

/**
 * Whether another system's signed call starts the routine (ADR-386).
 *
 * @param action - The routine, or the little of it the answer depends on.
 */
export function isWebhookRoutine(action: Pick<ScheduledAction, 'trigger_kind'>): boolean {
  return action.trigger_kind === 'webhook';
}

/**
 * Whether a routine has nothing left to run: its series or its watch is over.
 *
 * A null trigger says so for a schedule and a condition; a routine started by
 * calls sleeps with a null trigger until a call wakes it — never « finished ».
 *
 * @param action - The routine's clock and its armed instant.
 */
export function hasNoFutureLeft(
  action: Pick<ScheduledAction, 'trigger_kind' | 'next_trigger_at'>
): boolean {
  return !isWebhookRoutine(action) && action.next_trigger_at === null;
}

/** The kinds a weather routine may watch, in the order the studio names them. */
const WEATHER_KINDS = ['rain', 'drizzle', 'snow', 'thunderstorm'] as const;

/** The little of i18next's `t` the sentence needs. */
type Translate = TextTranslator;

function orList(parts: string[], locale: string): string {
  try {
    return new Intl.ListFormat(locale, { style: 'long', type: 'disjunction' }).format(parts);
  } catch {
    return parts.join(', ');
  }
}

/**
 * When a weather routine fires, as the server applies it (ADR-322 amendment
 * 2026-09-29): the kinds it watches, the horizon, the strict probability
 * floor — every figure the one the server publishes, never typed here.
 *
 * The kinds are the edited routine's own when it is a weather routine (the
 * studio carries them over unedited); every kind otherwise.
 *
 * @param rule - The published rule.
 * @param editing - The edited routine's stored condition, if any.
 * @param locale - The reader's locale, for the « or » list.
 * @param t - The translation function.
 * @returns The sentence, or `null` when the routine watches no kind this
 *   release knows — no claim rather than a false one.
 */
export function weatherRuleSentence(
  rule: WeatherConditionRule,
  editing: ConditionConfig | null,
  locale: string,
  t: Translate
): string | null {
  const stored = editing?.type === 'weather_change' ? editing.kinds : undefined;
  const kinds = WEATHER_KINDS.filter(kind => !stored?.length || stored.includes(kind));
  if (kinds.length === 0) return null;
  return t('scheduled_actions.studio.weather_rule', {
    kinds: orList(
      kinds.map(kind => t(`scheduled_actions.studio.weather_kind.${kind}`)),
      locale
    ),
    hours: rule.horizon_hours,
    percent: rule.min_precipitation_percent,
  });
}

/** Longest address a page watch keeps — the API's own bound (ADR-387). */
export const PAGE_URL_MAX_CHARS = 2048;

/** Every condition the studio knows how to edit, in the order it lists them. */
export const STUDIO_CONDITION_TYPES: readonly ConditionType[] = [
  'task_overdue',
  'weather_change',
  'mail_match',
  'document_added',
  'calendar_event',
  'page_change',
  'news_match',
  'sms_received',
  'health_threshold',
  'ticket_needs_me',
  'birthday_upcoming',
];

/** The conditions whose form shows the one text filter. */
export const QUERY_CONDITION_TYPES: readonly ConditionType[] = [
  'mail_match',
  'calendar_event',
  'page_change',
  'news_match',
  'sms_received',
];

/** The conditions that watch nothing without their text filter. */
export const QUERY_REQUIRED_CONDITION_TYPES: readonly ConditionType[] = [
  'mail_match',
  'news_match',
];

/** The conditions read from LIA's own records: the studio says what each reads. */
export const SOURCE_HINT_CONDITION_TYPES: readonly ConditionType[] = [
  'news_match',
  'sms_received',
  'health_threshold',
  'ticket_needs_me',
  'birthday_upcoming',
];

/**
 * The conditions this server can check: it publishes a check interval for each type it
 * knows, so a type it predates is not offered. Until it has answered, every type the
 * studio knows is listed.
 *
 * @param checkMinutes - The published check interval per condition type.
 */
export function offeredConditionTypes(
  checkMinutes: Partial<Record<ConditionType, number>> | undefined
): readonly ConditionType[] {
  if (!checkMinutes) return STUDIO_CONDITION_TYPES;
  return STUDIO_CONDITION_TYPES.filter(type => checkMinutes[type] !== undefined);
}

/** What stops a health level before it is sent: none, or one that is not above zero. */
export function healthLevelProblem(level: string): 'value_required' | null {
  const value = Number(level);
  return level.trim() !== '' && Number.isFinite(value) && value > 0 ? null : 'value_required';
}

/**
 * What stops a birthday window before it is sent: not a whole number of days from zero
 * to the server's bound. None reads as the day itself.
 *
 * @param days - The days typed.
 * @param max - The server's bound; unknown until it said, and then unchecked here.
 */
export function birthdayDaysProblem(days: string, max: number | undefined): 'days_invalid' | null {
  if (days.trim() === '') return null;
  const value = Number(days);
  const whole = Number.isInteger(value) && value >= 0;
  return whole && (max === undefined || value <= max) ? null : 'days_invalid';
}

/**
 * A check interval in whole hours, or null when it is said in minutes: two hours at
 * least and nothing left over — « every 360 min » is a sum left to the reader. The
 * server's own sentence follows the same rule (`core/i18n_routine_triggers`).
 */
export function cadenceHours(minutes: number): number | null {
  return minutes >= 120 && minutes % 60 === 0 ? minutes / 60 : null;
}

/**
 * What stops a watched page's address before it is sent (ADR-387): none, or
 * one that is not an http(s) address with a host and no credentials. Where it
 * resolves is the server's to judge, at every read.
 */
export function pageUrlProblem(raw: string): 'url_required' | 'url_invalid' | null {
  const url = raw.trim();
  if (!url) return 'url_required';
  if (!/^https?:\/\/[^\s/?#@]+(?:[/?#]\S*)?$/i.test(url)) return 'url_invalid';
  return null;
}

/**
 * Whether two conditions watch the same thing until the same day.
 *
 * Field by field rather than by JSON: the server stores the keys in its own
 * order, and a spelling difference must not read as an edit — sending an
 * unchanged condition re-arms the routine and, on a new filter, starts its
 * ledger over.
 *
 * @param a - The form's condition.
 * @param b - The stored condition.
 */
export function sameCondition(a: ConditionConfig | null, b: ConditionConfig | null): boolean {
  if (!a || !b) return a === b;
  const fields = (c: ConditionConfig) => [
    c.type,
    c.query ?? '',
    c.until ?? '',
    c.within_hours ?? null,
    c.url ?? '',
    c.contains ?? '',
    c.metric ?? '',
    c.direction ?? '',
    c.value ?? null,
    // No window is the day itself: the same watch, however it was spelled.
    c.within_days ?? 0,
    // A set: the server stores the kinds sorted, each once.
    [...new Set(c.kinds ?? [])].sort().join(','),
  ];
  return JSON.stringify(fields(a)) === JSON.stringify(fields(b));
}

/**
 * Title of a duplicated routine: the source, marked as a copy, within bounds.
 *
 * When the pair does not fit `title`'s column bound, the TITLE is trimmed
 * rather than the mark — losing the mark would leave two identically-named
 * routines, which is exactly what the reader is duplicating to avoid. An
 * absurdly long mark degrades to the mark alone rather than overflowing,
 * because the API would refuse the create outright.
 *
 * @param title - Title of the routine being duplicated.
 * @param suffix - Localized copy marker.
 * @returns A title at most `SCHEDULED_ACTION_TITLE_MAX_LENGTH` long.
 */
export function duplicateTitle(title: string, suffix: string): string {
  const combined = `${title} ${suffix}`;
  if (combined.length <= SCHEDULED_ACTION_TITLE_MAX_LENGTH) return combined;
  const room = SCHEDULED_ACTION_TITLE_MAX_LENGTH - suffix.length - 1;
  return room > 0
    ? `${trimToUnits(title, room)} ${suffix}`
    : trimToUnits(suffix, SCHEDULED_ACTION_TITLE_MAX_LENGTH);
}

/**
 * Cut a string to at most `units` UTF-16 code units, never mid-character.
 *
 * `slice` counts code units, and an emoji is two of them: a cut landing
 * between the pair leaves a lone surrogate, which renders as the replacement
 * glyph and is not well-formed text to send to an API. "🏃 Course du matin"
 * is an ordinary routine title, so this is reachable, not theoretical.
 *
 * @param value - Text to shorten.
 * @param units - Hard upper bound, in the units the column counts.
 * @returns `value` cut to at most `units`, one code unit shorter when the
 *   boundary would have split a pair.
 */
function trimToUnits(value: string, units: number): string {
  if (value.length <= units) return value;
  const cut = value.slice(0, units);
  // A trailing HIGH surrogate means its partner was left behind.
  return /[\uD800-\uDBFF]$/.test(cut) ? cut.slice(0, -1) : cut;
}

// =============================================================================
// Chronological order and numbering (ADR-265)
// =============================================================================

/** A routine with its rank in trigger-time order, 1-based. */
export interface NumberedAction {
  action: ScheduledAction;
  number: number;
}

/**
 * The FIRST moment of a served day, as `HH:MM`, or an end-of-day sentinel.
 *
 * Read from `times_of_day`, which the SERVER materialised: a routine using a
 * step (`every 2 h from 08:00`) has no single stored hour, and expanding the
 * step here to find one would be a second reading of the schedule. A routine
 * whose payload predates the field sorts LAST rather than first — an unknown
 * time must not claim midnight.
 */
export function firstMomentOf(action: Pick<ScheduledAction, 'times_of_day'>): string {
  return action.times_of_day?.[0] ?? '99:99';
}

/**
 * Order two routines by the time of day they first fire at.
 *
 * The first moment, then the title in the reader's language (numeric, so
 * "Routine 2" precedes "Routine 10"; accent-insensitive), then the id — so the
 * order is total and the numbers it produces are deterministic whatever order
 * the API returned the rows in.
 *
 * The API's own order (`next_trigger_at`) is deliberately NOT used: it moves
 * every day as runs happen, and three other readers depend on it (the hub,
 * the briefing, the automation tool), so the sort lives here, at the display.
 */
export function compareByTriggerTime(
  a: ScheduledAction,
  b: ScheduledAction,
  collator: Intl.Collator
): number {
  return (
    firstMomentOf(a).localeCompare(firstMomentOf(b)) ||
    collator.compare(a.title, b.title) ||
    (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
  );
}

/**
 * Number the routines in trigger-time order.
 *
 * A paused routine keeps its rank: toggling never renumbers, so the number a
 * reader memorised on the timeline still names the same card. Creating or
 * rescheduling a routine does renumber — a rank is an order, not an identity.
 *
 * @param actions - The routines, in any order.
 * @param locale - BCP-47 locale for the title tie-break.
 */
export function numberByTriggerTime(
  actions: readonly ScheduledAction[],
  locale: string
): NumberedAction[] {
  const collator = new Intl.Collator(locale, { sensitivity: 'base', numeric: true });
  return [...actions]
    .sort((a, b) => compareByTriggerTime(a, b, collator))
    .map((action, index) => ({ action, number: index + 1 }));
}

// =============================================================================
// The grid: hours × days
// =============================================================================

/** ISO weekdays, Monday first — the form and the grid agree on this. */
export const ISO_WEEKDAYS = [1, 2, 3, 4, 5, 6, 7] as const;

/** The 24 hour rows of the grid. */
export const GRID_HOURS = Array.from({ length: 24 }, (_, hour) => hour);

/** One chip in one cell of the grid: a routine at ONE instant of the week. */
export interface TimelineEntry {
  number: number;
  action: ScheduledAction;
  /** Where the chip goes — always known, it ships with the routine. */
  slot: ScheduledActionWeekSlot;
  /** How the run serving that instant ended; null when unknown or not yet due. */
  cell: ScheduledActionWeekCell | null;
}

/** Key of a grid cell. */
export function timelineKey(day: number, hour: number): string {
  return `${day}:${hour}`;
}

/**
 * Place one chip per INSTANT of the current week, and colour it if we can.
 *
 * **Position comes from the ROUTINE** (`week_slots`, computed server-side and
 * shipped with the listing), so the grid is never empty: an empty grid is a
 * blocking regression (owner arbitration 2026-09-06), and a monthly or
 * stepped recurrence cannot be positioned by the browser without re-reading
 * the schedule — the second authority ADR-265 forbids.
 *
 * **Colour comes from `/week`**, matched on the INSTANT. When that request has
 * not answered, every chip is idle and the timeline says the states are
 * unavailable — losing it costs a colour, never a chip.
 *
 * One chip per instant, not per day: the previous version placed one chip per
 * DAY from a single `trigger_hour`, so a routine firing at 08:00 and 18:00
 * drew one chip carrying the 08:00 state and the 18:00 failure was invisible.
 *
 * A condition routine has no schedule to place (ADR-322): its chips are the
 * checks that FIRED this week, and they arrive with `/week`, which is the only
 * reader of what ran. Losing that request costs a watch its chips — there was
 * nothing scheduled to draw anyway.
 *
 * @param numbered - Routines in chronological order (`numberByTriggerTime`).
 * @param week - The current week's run outcomes, or null when unavailable.
 */
export function buildTimelineGrid(
  numbered: readonly NumberedAction[],
  week: ScheduledActionWeekResponse | null
): Map<string, TimelineEntry[]> {
  const cells = weekCellsByRoutine(week);
  const grid = new Map<string, TimelineEntry[]>();
  for (const entry of numbered) {
    const { action } = entry;
    const ran = cells.get(action.id) ?? [];
    for (const slot of placedSlots(action, ran)) {
      const key = timelineKey(slot.day, slot.hour);
      const bucket = grid.get(key) ?? [];
      bucket.push({
        number: entry.number,
        action,
        slot,
        cell: ran.find(cell => cell.slot_at === slot.slot_at) ?? null,
      });
      grid.set(key, bucket);
    }
  }
  return grid;
}

/** The week's cells of each routine, by id; empty when `/week` did not answer. */
function weekCellsByRoutine(
  week: ScheduledActionWeekResponse | null
): Map<string, readonly ScheduledActionWeekCell[]> {
  return new Map((week?.actions ?? []).map(actionWeek => [actionWeek.id, actionWeek.cells]));
}

/**
 * Where a routine's chips go: its scheduled instants, or — for a condition
 * routine — the checks that fired. Anything off the 7 × 24 grid is dropped.
 */
function placedSlots(
  action: ScheduledAction,
  ran: readonly ScheduledActionWeekCell[]
): ScheduledActionWeekSlot[] {
  const slots: readonly ScheduledActionWeekSlot[] = isConditionRoutine(action)
    ? ran
    : (action.week_slots ?? []);
  return slots.filter(slot => slot.day >= 1 && slot.day <= 7 && slot.hour >= 0 && slot.hour <= 23);
}

// =============================================================================
// What a chip says
// =============================================================================

/** The colour of a chip — one tone per fact the reader asked for. */
export type ChipTone = 'idle' | 'success' | 'failure' | 'proposed' | 'paused';

/** Why an idle chip is idle, when there is a reason worth stating. */
export type ChipReason =
  | 'skipped_condition'
  | 'skipped_hitl'
  | 'skipped_busy'
  | 'skipped_quota'
  | 'skipped_late';

export interface ChipState {
  tone: ChipTone;
  reason: ChipReason | null;
  /** The routine is running right now. */
  executing: boolean;
}

/**
 * Decide a chip's state from the routine and the week's facts for its day.
 *
 * Paused outranks everything: a routine that is switched off is inert, and
 * greying it says so before any history does. Then the last run of the slot:
 * success, failure, or a proposal waiting for the reader's click. A skip keeps
 * the idle colour — nothing ran — but carries its reason, because "not run",
 * "the condition was not met", "the usage limit stood it aside" and "its hour
 * had passed for too long" are different answers to "why is it white?".
 */
export function chipState(
  action: ScheduledAction,
  cell: ScheduledActionWeekCell | null
): ChipState {
  const executing = action.status === 'executing';
  if (!action.is_enabled) return { tone: 'paused', reason: null, executing };
  switch (cell?.outcome) {
    case 'success':
      return { tone: 'success', reason: null, executing };
    case 'failure':
      return { tone: 'failure', reason: null, executing };
    case 'proposed':
      return { tone: 'proposed', reason: null, executing };
    case 'skipped_condition':
    case 'skipped_hitl':
    case 'skipped_busy':
    case 'skipped_quota':
    case 'skipped_late':
      return { tone: 'idle', reason: cell.outcome, executing };
    default:
      return { tone: 'idle', reason: null, executing };
  }
}

// =============================================================================
// Zones and dates
// =============================================================================

/** The distinct zones the routines are scheduled in, first seen first. */
export function routineZones(actions: readonly Pick<ScheduledAction, 'user_timezone'>[]): string[] {
  return [...new Set(actions.map(a => a.user_timezone))];
}

/** en-US short weekday names, in ISO order (index 0 = Monday). */
const WEEKDAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

/**
 * The ISO weekday of an instant in a zone, or null when the zone is unknown.
 *
 * `Intl` is the only thing here that reads a zone, and it reads a NAME, never
 * a schedule: this is the fallback for the column to highlight when the
 * server's week is unavailable, not a second reading of the cron.
 */
export function isoWeekdayInZone(instant: Date, timeZone: string): number | null {
  try {
    const name = new Intl.DateTimeFormat('en-US', { timeZone, weekday: 'short' }).format(instant);
    const index = WEEKDAY_NAMES.indexOf(name);
    return index === -1 ? null : index + 1;
  } catch {
    return null;
  }
}

/**
 * The seven calendar dates of a week, Monday first, from its `YYYY-MM-DD` start.
 *
 * Pure calendar arithmetic in UTC: the week start is a local DATE, not an
 * instant, so no zone must ever touch it.
 */
export function weekDates(weekStart: string): string[] {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(weekStart);
  if (!match) return [];
  const [, y, m, d] = match;
  return ISO_WEEKDAYS.map(offset => {
    const date = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d) + offset - 1));
    return date.toISOString().slice(0, 10);
  });
}

/** DOM id of a routine's card — the target a grid chip scrolls and focuses. */
export function routineCardId(actionId: string): string {
  return `routine-card-${actionId}`;
}

// =============================================================================
// Keyboard: the grid is ONE tab stop
// =============================================================================

/**
 * Identity of a chip on the grid: a routine at ONE instant of the week.
 *
 * The minute is part of the key. Keyed by `(routine, day)` alone, a routine
 * firing at 08:00 and 18:00 on Monday produced two chips with the SAME key —
 * measured: `distinct: 1` — so the roving focus could reach only one of them
 * and React saw a duplicate key.
 */
export function chipKey(actionId: string, day: number, hour: number, minute: number): string {
  return `${actionId}:${day}:${hour}:${minute}`;
}

/** Keys that move the roving focus; anything else is left to the browser. */
export type RovingKey = 'ArrowRight' | 'ArrowDown' | 'ArrowLeft' | 'ArrowUp' | 'Home' | 'End';

/**
 * The chip to focus after a key press, or null when the key does not move.
 *
 * Fifty routines draw up to 350 chips; as individual tab stops they would
 * stand between the reader and the cards. The grid is therefore ONE stop and
 * the arrows walk it in reading order (rows, then days), wrapping at the
 * ends, with Home/End for the extremes. A current key that is no longer on
 * the grid (a routine deleted under the reader's finger) restarts from the
 * first chip.
 */
export function rovingTarget(keys: readonly string[], current: string | null, key: string) {
  if (keys.length === 0) return null;
  const index = current === null ? -1 : keys.indexOf(current);
  switch (key) {
    case 'ArrowRight':
    case 'ArrowDown':
      return keys[index === -1 ? 0 : (index + 1) % keys.length] ?? null;
    case 'ArrowLeft':
    case 'ArrowUp':
      return keys[index === -1 ? 0 : (index - 1 + keys.length) % keys.length] ?? null;
    case 'Home':
      return keys[0] ?? null;
    case 'End':
      return keys[keys.length - 1] ?? null;
    default:
      return null;
  }
}
