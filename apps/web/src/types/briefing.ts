import type { LLMUsage } from '@/types/llm-usage';
import type {
  CinemaFilm,
  CinemaPickState,
  GuideState,
  KeptState,
  TonightPool,
  TvAiring,
  TvBroadcast,
  TvChannel,
} from '@/types/media';
import type { TicketStatus } from '@/types/workboard';
import type { NewsContentRef, NewsPageData } from '@/types/news';
import type { StreamTonight } from '@/types/media-stream';

export type { LLMUsage };

/**
 * TypeScript types — mirror of apps/api/src/domains/briefing/schemas.py.
 *
 * Keep these in sync when adjusting the backend Pydantic models.
 */

// =============================================================================
// Status
// =============================================================================

// 'hidden' (UXR Lot 5, B4): user-hidden section — the backend emits a pure
// placeholder (no fetch, no cache IO) and the grid never renders it.
// 'pending' (progressive dashboard, D2/D3): the initial response could not serve the
// section without its slow source; its own read follows. Drawn as a skeleton, never
// as a missing source.
export type CardStatus = 'ok' | 'empty' | 'error' | 'not_configured' | 'hidden' | 'pending';

// =============================================================================
// Grid preferences (UXR Lot 5, B4)
// =============================================================================

/** The briefing section names — MUST mirror backend SECTION_NAMES (the
 *  ``BriefingSection`` union below); completeness pinned by tests. */
export const BRIEFING_SECTION_NAMES: readonly BriefingSection[] = [
  'weather',
  'agenda',
  'mails',
  'birthdays',
  'reminders',
  'health',
  'sms',
  'for_you',
  'tasks',
  'documents',
  'workboard',
  'media',
  'news',
];

export interface BriefingPreferences {
  hidden: BriefingSection[];
  order: BriefingSection[];
}

// =============================================================================
// Per-section payloads
// =============================================================================

export interface DailyForecastItem {
  date_iso: string;
  temp_min_c: number;
  temp_max_c: number;
  condition_code: string;
  icon_emoji: string;
  /** Highest chance of rain of the day's two halves, %. Absent from cards cached before 2026-11-20. */
  precipitation_percent?: number | null;
  /** Highest chance of thunderstorm of the day, %. */
  thunderstorm_percent?: number | null;
}

/** One hour of the card's 24-hour chart, as the provider forecast it. */
export interface HourlyForecastPoint {
  /** Start instant (UTC, ISO 8601). */
  starts_at: string;
  /** Start of the hour, 'HH:MM' on the person's clock. */
  time_local: string;
  temperature_c: number;
  /** Chance of rain within the hour, % (null: not given). */
  precipitation_percent: number | null;
  /** Condition code, OWM 'main' vocabulary. */
  condition_code: string;
}

/** The provider's severity scale. */
export type OfficialAlertSeverity = 'EXTREME' | 'SEVERE' | 'MODERATE' | 'MINOR' | 'UNKNOWN';

/** What an official alerts reading holds: what kind of nothing an empty list is. */
export type OfficialAlertsState = 'used' | 'empty' | 'not_covered' | 'unavailable';

/** One official alert: the issuing authority's own words, never translated. */
export interface OfficialAlertItem {
  title: string;
  severity: OfficialAlertSeverity;
  /** The provider's event code ('WIND'), '' when unset. */
  event_type: string;
  starts_at: string;
  ends_at: string | null;
  /** Start, 'HH:MM' on the person's clock. */
  starts_local: string;
  starts_date_iso: string;
  ends_local: string | null;
  ends_date_iso: string | null;
  /** Started when the card was built (else announced). */
  in_force: boolean;
  source_name: string;
  source_url: string;
}

export interface OfficialAlertsData {
  state: OfficialAlertsState;
  alerts: OfficialAlertItem[];
  truncated: boolean;
}

export type ForecastAlertKind = 'rain' | 'thunderstorm' | 'snow' | 'drizzle';

export interface ForecastAlert {
  kind: ForecastAlertKind;
  /** Local 24 h start time of the upcoming change, e.g. '23:00' */
  time: string;
}

export interface AirQuality {
  /**
   * Index value when the CHOSEN index provides one. National indexes
   * (e.g. `fra_atmo`) ship a category with no number — render on the
   * category, never gate on this value.
   */
  value: number | null;
  /** Provider's own localized category — never re-derive it from `value`. */
  category: string;
  /** Display name of the index ('IQA (FR)', 'Universal AQI'). */
  index_label: string;
}

export interface PollenItem {
  name: string;
  category: string;
  index: number | null;
}

export interface WeatherData {
  temperature_c: number;
  temperature_min_c: number | null;
  temperature_max_c: number | null;
  condition_code: string;
  description: string;
  icon_emoji: string;
  location_city: string | null;
  /** Wind speed in km/h */
  wind_speed_kmh: number | null;
  /**
   * 8-point compass CODE (N, NE, E, SE, S, SW, W, NW) — not a display label.
   * The abbreviations are language-specific, so resolve it through
   * `dashboard.briefing.cards.weather.wind_cardinal.<CODE>`.
   */
  wind_direction_cardinal: string | null;
  /** Next 3 h precipitation probability (0.0 – 1.0) */
  precipitation_probability: number | null;
  /** Structured upcoming-change alert. Null when nothing notable is expected. */
  forecast_alert: ForecastAlert | null;
  /** 5-day daily forecast (today + next 4 days) */
  daily_forecast: DailyForecastItem[];
  /** Air quality at the weather point. Null when not enriched. */
  air_quality: AirQuality | null;
  /** In-season pollen types for today (empty when none or not enriched). */
  pollen: PollenItem[];
  // 2026-11-20 additions: absent from a card cached before them, read defensively.
  feels_like_c?: number | null;
  humidity_percent?: number | null;
  pressure_hpa?: number | null;
  uv_index?: number | null;
  /** Today's sunrise and sunset, 'HH:MM' on the person's clock. */
  sunrise_local?: string | null;
  sunset_local?: string | null;
  /** The next hours, one point per hour (24 at most). */
  hourly_forecast?: HourlyForecastPoint[];
  /** Official alerts in force or announced within the next 24 hours. */
  official_alerts?: OfficialAlertsData | null;
  /** The person's local date when the card was built, 'YYYY-MM-DD'. */
  today_iso?: string | null;
}

export interface AgendaEventItem {
  classification?: import('@/lib/content-classification').ContentClassification | null;
  /** Existing server identity/date; optional for payloads cached before ADR-322. */
  id?: string | null;
  start_at?: string | null;
  title: string;
  start_local: string;
  end_local: string | null;
  /** Date-first interval; absent on cached payloads predating the presentation. */
  time_range_local?: string | null;
  location: string | null;
  /** The calendar it was read from (`primary` is an alias the Tools resolve); absent before 2026-11-07. */
  calendar_id?: string | null;
  /** The video call's web address, when the event holds one. */
  conference_url?: string | null;
}

export interface AgendaData {
  events: AgendaEventItem[];
}

export interface MailItem {
  classification?: import('@/lib/content-classification').ContentClassification | null;
  /** Where the mail stands in its conversation, when the mailbox could tell (ADR-379). */
  reply_state?: import('@/lib/mail-reply-state').ReplyState | null;
  sender_name: string | null;
  sender_email: string | null;
  subject: string;
  received_local: string;
  /** The provider's message id; absent on payloads cached before it was sent. */
  id?: string | null;
}

export interface MailsData {
  items: MailItem[];
  /**
   * The inbox's exact unread figure, as the mailbox counts it; null when it could
   * not tell — never the length of the page in `items` (ADR-185).
   */
  total_unread_today: number | null;
}

export interface BirthdayItem {
  contact_name: string;
  /** ISO 8601 'YYYY-MM-DD' if year known, '--MM-DD' otherwise */
  date_iso: string;
  days_until: number;
  /** Age the contact will turn at the upcoming birthday (null if birth year unknown) */
  age_at_next: number | null;
  /** The contact in its provider's book; absent before 2026-11-07. */
  contact_id?: string | null;
  /** Its first address and first number, to write to or call them. */
  email?: string | null;
  phone?: string | null;
}

export interface BirthdaysData {
  items: BirthdayItem[];
}

export interface ReminderItem {
  /**
   * The reminder's own id.
   *
   * Optional because a payload cached before this field still parses. The card
   * only offers "cancel" on rows that carry one: acting on a reminder we
   * cannot name exactly is how the wrong one gets cancelled.
   */
  id?: string | null;
  content: string;
  trigger_at_local: string;
  /**
   * True when this reminder repeats.
   *
   * Cancelling from the card deletes the ROW, so for a repeating reminder it
   * removes every future occurrence. Optional because a payload cached before
   * this field still parses; absent reads as "does not repeat", which is what
   * every reminder was before 2026-09-06.
   */
  repeats?: boolean;
}

export interface RemindersData {
  items: ReminderItem[];
}

export type HealthKind = 'steps' | 'heart_rate';

export interface HealthSummaryItem {
  kind: HealthKind;
  /** Today's value (SUM for steps, AVG for heart_rate). null if no samples today */
  value_today: number | null;
  /** Per-day average over the rolling window. null if window is empty */
  value_avg_window: number | null;
  unit: string;
  /** Length of the rolling window (typically 14) */
  window_days: number;
  /** Number of days in the window with at least one sample */
  days_with_data: number;
}

export interface HealthData {
  items: HealthSummaryItem[];
}

export interface ForYouLoopItem {
  id: string;
  subject: string;
  counterparty: string | null;
  /** 'user_owes' | 'waiting_on_other' */
  direction: string;
  /** ISO 8601 datetime (UTC), advisory deadline */
  due_hint: string | null;
  days_open: number;
}

export interface ForYouAutomationItem {
  id: string;
  title: string;
  /** ISO 8601 datetime (UTC) */
  executed_at: string | null;
  /** ISO 8601 datetime (UTC) */
  next_trigger_at: string | null;
  /**
   * Pre-formatted local execution time ('06:00', '06:00 demain', …) —
   * backend-formatted with the profile timezone + language, same doctrine
   * as the reminders card. Null on recent-execution rows.
   */
  next_trigger_local: string | null;
}

export interface ForYouData {
  open_loops: ForYouLoopItem[];
  recent_automations: ForYouAutomationItem[];
  next_automation: ForYouAutomationItem | null;
}

export interface TaskItem {
  title: string;
  /** ISO date 'YYYY-MM-DD' of the due day, if any */
  due_date_iso: string | null;
  /** Days from the user's local today to the due day (negative = overdue) */
  days_until_due: number | null;
  overdue: boolean;
  /** The provider's task id; absent on payloads cached before it was sent. */
  id?: string | null;
  /** Its list, by its real id (never an alias); null when it could not be read. */
  list_id?: string | null;
  /** Its list's name (the card gathers every list); absent on payloads cached before it was sent. */
  list_name?: string | null;
}

export interface TasksData {
  /** Every task due today or within the horizon; the late ones up to the card's count. */
  items: TaskItem[];
  /** Every late task read: the rows may show fewer, and the card states the rest. */
  overdue_count: number;
  /** A list could not be read, or was read in part: the card may hold more. */
  partial?: boolean;
  /** How many days after today the card's window holds; absent on an older cached payload. */
  horizon_days?: number | null;
}

export interface DocumentItem {
  name: string;
  /** Pre-formatted local modification time (backend, reminders doctrine) */
  modified_local: string;
  web_view_link: string | null;
  mime_type: string | null;
  /** Its folders from the top of the drive, empty at the top; null when unknown. */
  path: string | null;
  /** The drive's file id; absent on payloads cached before it was sent. */
  id?: string | null;
}

export interface DocumentsData {
  items: DocumentItem[];
  /** The drive these files are on: a connector type. */
  provider: string | null;
}

/** One ticket waiting on the person, as the workboard card lists it. */
export interface WorkboardTicketItem {
  id: string;
  title: string;
  /** The ticket's column (a workboard `TicketStatus`). */
  status: TicketStatus;
  /** ISO 8601 due instant (UTC), if any. */
  due_at: string | null;
  /** Past its due instant and still open (computed server-side). */
  overdue: boolean;
  /**
   * Name of the category the ticket is filed under; null for none, absent in
   * a cached bundle that predates categories.
   */
  category?: string | null;
}

/**
 * What on the board needs the person (ADR-276). Every count is an exact
 * aggregate over its whole set (ADR-185); `items` is a short page of the
 * « needs me » set, never its measure.
 */
export interface WorkboardPreviews {
  needs_me: WorkboardTicketItem[];
  /** Absent in caches predating « my tickets ». */
  held_by_me?: WorkboardTicketItem[];
  held_by_lia: WorkboardTicketItem[];
  held_by_peers: WorkboardTicketItem[];
  overdue: WorkboardTicketItem[];
  open_total: WorkboardTicketItem[];
}

/** One of tonight's broadcasts, as the Media card shows it (the section's own pick). */
export interface MediaTonightPick {
  broadcast: TvBroadcast;
  channel: TvChannel;
}

/**
 * Tonight on the person's screens (Media, lot I): the section's picks as they are, the cinema's
 * best-rated film and the airings of their kept films in the guide's evening. Each source says
 * why it has nothing; hours are on the guide's clock (`zone`).
 */
export interface MediaData {
  /** Absent in a bundle cached before Stream. */
  stream?: StreamTonight;
  country: string;
  zone: string;
  /** Tonight's TV day (past 01:00, the evening ahead); `null` until the guide is read. */
  day: string | null;
  guide_state: GuideState;
  pool: TonightPool | null;
  broadcasts: MediaTonightPick[];
  cinema_state: CinemaPickState;
  film: CinemaFilm | null;
  kept_state: KeptState;
  kept: TvAiring[];
  /** How many airings of kept films tonight the read found: the cut is stated from it. */
  kept_found: number;
  /** Whether `kept_found` is all of them; else it is « at least » (ADR-185). */
  kept_exact: boolean;
}

export interface WorkboardData {
  needs_me: number;
  /** Open tickets the person holds; absent/null in caches predating this count. */
  held_by_me?: number | null;
  held_by_lia: number;
  /** Exact peer-filter count; absent/null in caches predating this field. */
  held_by_peers?: number | null;
  overdue: number;
  open_total: number;
  items: WorkboardTicketItem[];
  /** Absent/null in legacy caches; supplied groups are known, bounded previews. */
  previews?: WorkboardPreviews | null;
}

// =============================================================================
// Generic envelopes
// =============================================================================

export type SectionData =
  | WeatherData
  | AgendaData
  | MailsData
  | BirthdaysData
  | RemindersData
  | HealthData
  | SmsData
  | ForYouData
  | TasksData
  | DocumentsData
  | WorkboardData
  | MediaData
  | NewsData
  | null;

export interface CardSection<T extends SectionData = SectionData> {
  status: CardStatus;
  data: T | null;
  /** ISO 8601 datetime (UTC) */
  generated_at: string;
  error_code: string | null;
  error_message: string | null;
  /** D-04: true when served from the Redis cache (not fetched live). */
  from_cache: boolean;
  /**
   * D-04, ERROR + data only: when the STALE payload shown alongside the
   * error was originally generated (ISO 8601 UTC).
   */
  stale_generated_at: string | null;
  /** D-04, ERROR only: when the failed live fetch was attempted (ISO UTC). */
  last_attempt_at: string | null;
}

export interface TextSection {
  text: string;
  /** ISO 8601 datetime (UTC) */
  generated_at: string;
  /** Token + cost breakdown for this LLM call. null when fallback path was taken. */
  usage: LLMUsage | null;
}

/**
 * The windows the cards were built with — published by GET /briefing/cards so
 * the UI states the number the fetcher actually used (never one typed into a
 * locale file: prompt audit 2026-09-12, A.6).
 */
export interface BriefingWindows {
  birthdays_horizon_days: number;
  health_window_days: number;
  agenda_lookahead_hours: number;
  tasks_horizon_days: number;
  weather_forecast_days: number;
}

export interface SmsCardItem {
  id: string;
  sender: string;
  display_name: string;
  received_at: string;
  date_kind: string;
  body_excerpt: string;
  body_truncated: boolean;
}

export interface SmsData {
  timezone: string;
  total: number;
  window_total: number;
  window_start: string;
  as_of: string;
  latest_at: string | null;
  /** Absent on older metadata-only server bundles during a rolling upgrade. */
  items?: SmsCardItem[];
}

export interface CardsBundle {
  /** Optional for bundles cached before News existed. */
  news?: CardSection<NewsData>;
  /** Optional for pre-SMS server bundles during a rolling upgrade. */
  sms?: CardSection<SmsData>;
  weather: CardSection<WeatherData>;
  agenda: CardSection<AgendaData>;
  mails: CardSection<MailsData>;
  birthdays: CardSection<BirthdaysData>;
  reminders: CardSection<RemindersData>;
  health: CardSection<HealthData>;
  for_you: CardSection<ForYouData>;
  tasks: CardSection<TasksData>;
  documents: CardSection<DocumentsData>;
  workboard: CardSection<WorkboardData>;
  /** Optional for bundles cached before the Media card. */
  media?: CardSection<MediaData>;
}

/** GET /briefing/cards/initial — what shows at once; the slow sections follow (spec §5.8). */
export interface BriefingInitialResponse {
  cards: CardsBundle;
  /** Sections to read next, one GET /briefing/sections/{name}?act= each. */
  pending: BriefingSection[];
  windows: BriefingWindows;
  /** The signed act every section and text request of this load presents. */
  act: string;
  /** ISO 8601 (UTC): after it, a request of the act answers 409. */
  act_expires_at: string;
  /** How many section requests may be open at once. */
  section_concurrency: number;
}

/** POST /briefing/text — the greeting and synthesis of an act's settled sections. */
export interface BriefingTextResponse {
  greeting: TextSection;
  synthesis: TextSection | null;
  /** True when a text generated for the same inputs served. */
  reused: boolean;
  /** uncertain: the generation's outcome is unknown and nothing relaunched it; sms_stale: SMS changed meanwhile. */
  state: 'ready' | 'uncertain' | 'sms_stale';
}

export interface BriefingResponse {
  windows: BriefingWindows;
  greeting: TextSection;
  synthesis: TextSection | null;
  cards: CardsBundle;
}

// =============================================================================
// Section identifiers and refresh request
// =============================================================================

export type BriefingSection =
  | 'weather'
  | 'agenda'
  | 'mails'
  | 'birthdays'
  | 'reminders'
  | 'health'
  | 'sms'
  | 'for_you'
  | 'tasks'
  | 'documents'
  | 'workboard'
  | 'media'
  | 'news';

/** One point of the brief, and the article whose picture a preview draws beside it. */
export interface NewsBriefPoint {
  text: string;
  /** The first article the point quotes: the one it opens. */
  ref: NewsContentRef | null;
  has_image: boolean;
}

/**
 * The feed's newest written digest, reduced to what a preview shows: its points, each with
 * the one article that illustrates it — never the passages it was written from.
 */
export interface NewsBrief {
  language: string;
  created_at: string;
  points: NewsBriefPoint[];
}

export interface NewsData {
  page: NewsPageData;
  /** LIA's newest written digest of the feed; absent from a bundle cached before it existed. */
  brief?: NewsBrief | null;
  collection: 'active' | 'paused' | 'manual' | 'disabled';
  sources: {
    total: number;
    paused: number;
    unavailable: number;
    unread: number;
    last_success_at: string | null;
  };
}

export type RefreshScope = BriefingSection | 'all';

export interface RefreshRequest {
  sections: RefreshScope[];
}

// =============================================================================
// Error code → CTA mapping (stable codes from backend constants.py)
// =============================================================================

export const ERROR_CODE_CONNECTOR_NOT_CONFIGURED = 'connector_not_configured';
/** The source is there, the person's address is not (the weather card). */
export const ERROR_CODE_LOCATION_NOT_CONFIGURED = 'location_not_configured';
export const ERROR_CODE_CONNECTOR_OAUTH_EXPIRED = 'connector_oauth_expired';
export const ERROR_CODE_CONNECTOR_NETWORK = 'connector_network';
export const ERROR_CODE_CONNECTOR_RATE_LIMIT = 'connector_rate_limit';
export const ERROR_CODE_INTERNAL = 'internal';
