/**
 * Pure helpers for the LLM admin Pricing form.
 *
 * Extracted from AdminLLMPricingSection.tsx so they can be unit-tested
 * without rendering the React component. The component imports + re-exports
 * these symbols at runtime — keep both files in lock-step.
 */

import type {
  LLMModelKindName,
  LLMProviderName,
  TimeSlotPricePayload,
} from '@/lib/actions/settings-actions';
import { providerDefersTools } from '@/lib/llm-tool-deferral';
import { ISO_WEEKDAYS } from '@/lib/recurrence';

/** Form data captured by the modal. The reasoning identity is written
 *  directly — a toggle and the depths left ticked — with no template mode:
 *  the checkboxes render the model's OWN family ladder, so copying another
 *  model's stored ladder could only remove depths this one accepts. */
export interface ModelPricingFormData {
  provider: LLMProviderName;
  model_name: string;
  max_input_tokens: number;
  max_output_tokens: number;
  supports_tools: boolean;
  supports_structured_output: boolean;
  supports_strict_mode: boolean;
  supports_streaming: boolean;
  supports_vision: boolean;
  // How many tools the model takes (ADR-404): deferred loading, and the most
  // tools LIA may bind eagerly as an input string ('' = no known ceiling).
  supports_deferred_tools: boolean;
  max_tools: string;
  // Reasoning + sampling, written directly.
  kind: LLMModelKindName;
  is_reasoning_model: boolean;
  reasoning_enum_values_csv: string;
  reasoning_doc_i18n_key: string;
  supports_temperature: boolean;
  supports_top_p: boolean;
  supports_frequency_penalty: boolean;
  supports_presence_penalty: boolean;
  // Pricing — semantic of the unit prices is given by `pricing_unit`
  // ('per_1m_tokens' for chat/text models, 'per_audio_*' for STT/TTS).
  pricing_unit: 'per_1m_tokens' | 'per_audio_minute' | 'per_audio_hour';
  input_unit_price: string;
  cached_input_unit_price: string | null;
  output_unit_price: string;
  // The audio pair of a speech-to-speech model (ADR-300): input strings,
  // '' = not declared. Both or neither, and only on a token-billed unit.
  audio_input_unit_price: string;
  audio_output_unit_price: string;
  // What a live model that sees bills a camera's images at (ADR-299 amendment
  // 2026-12-04): an input string, '' = not declared; token-billed units only.
  video_input_unit_price: string;
  // Time-slot tariff (ADR-223): the toggle drives the editor's visibility;
  // rows are kept in state even while the toggle is off so an accidental
  // toggle does not destroy the admin's typed windows.
  time_slots_enabled: boolean;
  time_slots: TimeSlotFormRow[];
}

/** One editable window row of the time-slot tariff. The prices and hours are
 *  input strings; `''` in cached means "no separate cache billing" (→ null on
 *  the wire), `''` elsewhere means "not filled in yet" (blocks submit). */
export interface TimeSlotFormRow {
  start_utc: string;
  end_utc: string;
  input_unit_price: string;
  cached_input_unit_price: string;
  output_unit_price: string;
  /** ISO weekdays of the UTC day the window starts on; all seven = every day. */
  weekdays: number[];
}

/** A fresh editor row — hours empty so the admin types both bounds, every day. */
export const EMPTY_TIME_SLOT_ROW: TimeSlotFormRow = {
  start_utc: '',
  end_utc: '',
  input_unit_price: '',
  cached_input_unit_price: '',
  output_unit_price: '',
  weekdays: [...ISO_WEEKDAYS],
};

/** Parse the stored ladder narrowing. Empty returns null, and that is the
 *  value the form writes when every depth is kept: "no narrowing" and
 *  "narrowed to everything" mean the same thing to `resolve_reasoning_profile`,
 *  and the empty one survives the family gaining a level.
 *
 *  It is no longer a free-text field — the widget cohesion rule this comment
 *  used to invoke went with the columns it guarded (ADR-245) — but the CSV
 *  stays the form's internal representation, so the parse/format pair is what
 *  the checkbox editor reads and writes. */
export function parseEnumValuesCsv(csv: string): string[] | null {
  const items = csv
    .split(',')
    .map(s => s.trim())
    .filter(Boolean);
  return items.length ? items : null;
}

/** Render an enum_values list back to a CSV input value (with separating
 *  ", " for readability). Inverse of {@link parseEnumValuesCsv} modulo
 *  whitespace normalisation. */
export function formatEnumValuesCsv(values: string[] | null | undefined): string {
  return values ? values.join(', ') : '';
}

/** Shape returned by {@link buildReasoningSamplingPayload}. The ladder and
 *  its clearing intent are mutually exclusive — the backend's
 *  ``model_validator`` refuses a payload carrying both. */
export interface ReasoningSamplingPayload {
  kind: LLMModelKindName;
  supports_temperature: boolean;
  supports_top_p: boolean;
  supports_frequency_penalty: boolean;
  supports_presence_penalty: boolean;
  reasoning_doc_i18n_key: string | null;
  is_reasoning_model?: boolean;
  reasoning_enum_values?: string[] | null;
  clear_reasoning_enum_values?: boolean;
}

/** Build the reasoning + sampling block of the create/update payload from
 *  the form state.
 *
 *  Always-explicit fields (saved per model regardless of template):
 *    - ``kind``, the four ``supports_*`` sampling flags,
 *      ``reasoning_doc_i18n_key``.
 *
 *  The reasoning identity is one of three branches:
 *    - Non-reasoning: ``is_reasoning_model=false`` and no ladder.
 *    - Reasoning: send the identity explicitly — the ladder the operator
 *      left ticked, or the clearing intent when nothing is narrowed.
 *
 * The `reasoning_template` mode is gone: the form renders the model's OWN
 * family ladder as checkboxes, so copying another model's stored ladder could
 * only remove depths that this one accepts. */
export function buildReasoningSamplingPayload(
  formData: ModelPricingFormData
): ReasoningSamplingPayload {
  const alwaysExplicit: ReasoningSamplingPayload = {
    kind: formData.kind,
    supports_temperature: formData.supports_temperature,
    supports_top_p: formData.supports_top_p,
    supports_frequency_penalty: formData.supports_frequency_penalty,
    supports_presence_penalty: formData.supports_presence_penalty,
    reasoning_doc_i18n_key: formData.reasoning_doc_i18n_key.trim() || null,
  };

  const ladder = formData.is_reasoning_model
    ? parseEnumValuesCsv(formData.reasoning_enum_values_csv)
    : null;

  // "No narrowing" cannot travel as a null: the update path builds its
  // change-set with exclude_none, so re-ticking every depth would be dropped
  // and the previous restriction would survive. The intent needs its own
  // shape — the same answer the emptied cached price already got.
  if (ladder === null) {
    return {
      ...alwaysExplicit,
      is_reasoning_model: formData.is_reasoning_model,
      clear_reasoning_enum_values: true,
    };
  }

  return { ...alwaysExplicit, is_reasoning_model: true, reasoning_enum_values: ladder };
}

// ============================================================================
// The audio pair (ADR-300) and the cached price — the two prices whose
// EMPTYING must travel as an explicit clearing on update, because the
// backend builds its change-set with exclude_none and would otherwise keep
// the old value.
// ============================================================================

/** Why the audio pair cannot be submitted, or null. */
export type AudioPairError = 'half_pair';

/** The pair is whole or absent; an audio unit ignores the cells (not shown). */
export function validateAudioPair(formData: ModelPricingFormData): AudioPairError | null {
  if (formData.pricing_unit !== 'per_1m_tokens') return null;
  const hasInput = formData.audio_input_unit_price.trim() !== '';
  const hasOutput = formData.audio_output_unit_price.trim() !== '';
  return hasInput !== hasOutput ? 'half_pair' : null;
}

/** The audio block of the create/update payload. */
export interface AudioPricesPayload {
  audio_input_unit_price?: string;
  audio_output_unit_price?: string;
  clear_audio_prices?: boolean;
}

/** Build the audio block from the form state.
 *
 *  A whole pair on a token-billed unit travels as two values. Otherwise the
 *  block is empty at create time (no audio rate) and the explicit clearing
 *  at update time — an omitted pair INHERITS the current row's. */
export function buildAudioPricesPayload(
  formData: ModelPricingFormData,
  mode: 'create' | 'update'
): AudioPricesPayload {
  const declared =
    formData.pricing_unit === 'per_1m_tokens' &&
    formData.audio_input_unit_price.trim() !== '' &&
    formData.audio_output_unit_price.trim() !== '';
  if (declared) {
    return {
      audio_input_unit_price: formData.audio_input_unit_price,
      audio_output_unit_price: formData.audio_output_unit_price,
    };
  }
  return mode === 'create' ? {} : { clear_audio_prices: true };
}

/** The camera rate block of the create/update payload (ADR-299 amendment 2026-12-04). */
export interface VideoPricePayload {
  video_input_unit_price?: string;
  clear_video_price?: boolean;
}

/** Whether the form offers a camera rate: on every live model (kind `realtime`), whatever
 *  its unit — the live meter reads it (ADR-299 amendment 2026-12-18) — and on a token-billed
 *  tariff, where an image rate has always been offered. A speech model billed by the minute
 *  or the hour takes no camera: nothing there to price. */
export function videoRateApplies(formData: ModelPricingFormData): boolean {
  return formData.kind === 'realtime' || formData.pricing_unit === 'per_1m_tokens';
}

/** Whether the camera rate must be typed: a live model whose « vision » capability says it
 *  sees is offered the camera, and its price is the vendor's (owner decision 2026-12-18:
 *  checked whenever a model is added). One that does not see takes 0 when left empty. */
export function videoRateRequired(formData: ModelPricingFormData): boolean {
  return formData.kind === 'realtime' && formData.supports_vision;
}

/** Build the camera rate block from the form state.
 *
 *  A typed rate the form offers travels as is, stated in the form's unit (amendment
 *  2026-12-18: per million image tokens, or per minute (hour) of shared video), so a
 *  change of unit restates it. A live model that takes no camera states 0 when left
 *  empty (owner decision 2026-12-18: « un 0 par défaut »). Otherwise the block is empty
 *  at create time (no camera rate) and the explicit clearing at update time — an omitted
 *  rate INHERITS the current row's, the cached price's own trap; a rate the form does not
 *  offer is never stored, and a model that sees is never priced 0 by default: left empty
 *  (the form requires it), its session offers no camera rather than a free one. */
export function buildVideoPricePayload(
  formData: ModelPricingFormData,
  mode: 'create' | 'update'
): VideoPricePayload {
  if (videoRateApplies(formData) && formData.video_input_unit_price.trim() !== '') {
    return { video_input_unit_price: formData.video_input_unit_price };
  }
  if (formData.kind === 'realtime' && !videoRateRequired(formData)) {
    return { video_input_unit_price: '0' };
  }
  return mode === 'create' ? {} : { clear_video_price: true };
}

/** Deferred tool loading as the API takes it (ADR-404): only where it means
 *  something — a tool-calling model of a provider LIA has a mechanism for — so a
 *  switch the form disabled never sends a stale `true`. */
function deferredToolsOf(formData: ModelPricingFormData): boolean {
  return (
    formData.supports_deferred_tools &&
    formData.supports_tools &&
    providerDefersTools(formData.provider)
  );
}

/** How many tools a NEW model takes (ADR-404): an empty ceiling is "no known
 *  ceiling"; a typed value is sent as typed (the API refuses a non-positive one). */
export function buildToolCapacityCreate(formData: ModelPricingFormData): {
  supports_deferred_tools: boolean;
  max_tools: number | null;
} {
  const raw = formData.max_tools.trim();
  return {
    supports_deferred_tools: deferredToolsOf(formData),
    max_tools: raw === '' ? null : Number(raw),
  };
}

/** How many tools an EDITED model takes (ADR-404). An emptied ceiling cannot
 *  travel as null — the backend drops nulls from its change-set — so it travels
 *  as its clearing, as an emptied cached price does. */
export function buildToolCapacityUpdate(
  formData: ModelPricingFormData
):
  | { supports_deferred_tools: boolean; max_tools: number }
  | { supports_deferred_tools: boolean; clear_max_tools: true } {
  const raw = formData.max_tools.trim();
  const supports_deferred_tools = deferredToolsOf(formData);
  return raw === ''
    ? { supports_deferred_tools, clear_max_tools: true }
    : { supports_deferred_tools, max_tools: Number(raw) };
}

/** The cached-price block of an UPDATE: a value, or its explicit clearing.
 *  Before this, an emptied cell sent `null`, which the backend dropped, so the
 *  old price silently survived the edit. (A creation sends the null itself:
 *  there is nothing to clear.) */
export function buildCachedPriceUpdate(
  formData: ModelPricingFormData
): { cached_input_unit_price: string } | { clear_cached_input_price: true } {
  const value = formData.cached_input_unit_price?.trim() ?? '';
  return value ? { cached_input_unit_price: value } : { clear_cached_input_price: true };
}

// ============================================================================
// Time-slot tariffs (ADR-223) — client-side mirror of the backend rules
// (``pricing_time_slots.py``). The server stays authoritative; this mirror
// exists so the admin gets immediate feedback instead of a 422 round-trip.
// ============================================================================

/** Validation verdict for the slot editor; null = rows are submittable. */
export type TimeSlotRowsError = 'incomplete' | 'zero_length' | 'overlap';

const HHMM_RE = /^(?:[01]\d|2[0-3]):[0-5]\d$/;

function hhmmToMinutes(value: string): number {
  const [hours, minutes] = value.split(':');
  return parseInt(hours, 10) * 60 + parseInt(minutes, 10);
}

const MINUTES_PER_DAY = 1440;
const MINUTES_PER_WEEK = 7 * MINUTES_PER_DAY;

/** Project a window onto the 10 080-minute week as non-wrapping [start,end)
 *  segments: one window per day it applies on, opening THAT day; a window whose
 *  end precedes its start runs into the next day, and Sunday's into Monday. */
function weekSegments(
  startMinute: number,
  endMinute: number,
  weekdays: readonly number[]
): Array<[number, number]> {
  const length =
    (((endMinute - startMinute) % MINUTES_PER_DAY) + MINUTES_PER_DAY) % MINUTES_PER_DAY;
  const segments: Array<[number, number]> = [];
  for (const day of weekdays) {
    const opening = (day - 1) * MINUTES_PER_DAY + startMinute;
    const closing = opening + length;
    if (closing <= MINUTES_PER_WEEK) {
      segments.push([opening, closing]);
    } else {
      segments.push([opening, MINUTES_PER_WEEK], [0, closing - MINUTES_PER_WEEK]);
    }
  }
  return segments;
}

/** True when the days name the whole week — "every day", sent as no days. */
function isEveryDay(weekdays: readonly number[]): boolean {
  return ISO_WEEKDAYS.every(day => weekdays.includes(day));
}

function isBlankOrNegativePrice(value: string): boolean {
  return value.trim() === '' || Number.isNaN(parseFloat(value)) || parseFloat(value) < 0;
}

/** True when a row misses a valid hour or carries a blank/negative price
 *  where one is required. The cached price may be blank (no cache billing). */
function timeSlotRowIncomplete(row: TimeSlotFormRow): boolean {
  return (
    !HHMM_RE.test(row.start_utc) ||
    !HHMM_RE.test(row.end_utc) ||
    isBlankOrNegativePrice(row.input_unit_price) ||
    isBlankOrNegativePrice(row.output_unit_price) ||
    (row.cached_input_unit_price.trim() !== '' && parseFloat(row.cached_input_unit_price) < 0) ||
    row.weekdays.length === 0
  );
}

/** True when any two windows share at least one minute of the week. */
function timeSlotRowsOverlap(rows: TimeSlotFormRow[]): boolean {
  const segmented = rows.map(row =>
    weekSegments(hhmmToMinutes(row.start_utc), hhmmToMinutes(row.end_utc), row.weekdays)
  );
  for (let index = 0; index < rows.length; index += 1) {
    for (let other = index + 1; other < rows.length; other += 1) {
      for (const [startA, endA] of segmented[index]) {
        for (const [startB, endB] of segmented[other]) {
          if (startA < endB && startB < endA) return true;
        }
      }
    }
  }
  return false;
}

/** Validate editor rows before submit. Mirrors the backend order: shape
 *  first (incomplete — a window on no day included), then zero-length
 *  windows, then overlap on the 10 080-minute week circle. */
export function validateTimeSlotRows(rows: TimeSlotFormRow[]): TimeSlotRowsError | null {
  if (rows.length === 0 || rows.some(timeSlotRowIncomplete)) return 'incomplete';
  if (rows.some(row => row.start_utc === row.end_utc)) return 'zero_length';
  return timeSlotRowsOverlap(rows) ? 'overlap' : null;
}

/** Build the `time_slots` wire field from the form state.
 *
 *  Token-billed + toggle on → the mapped rows (blank cached price → null).
 *  Otherwise: `undefined` at create time (flat pricing, field omitted) and
 *  `[]` at update time — the explicit clearing sentinel, because an omitted
 *  field INHERITS the current row's slots on the backend. */
export function buildTimeSlotsPayload(
  formData: ModelPricingFormData,
  mode: 'create' | 'update'
): TimeSlotPricePayload[] | undefined {
  const active = formData.pricing_unit === 'per_1m_tokens' && formData.time_slots_enabled;
  if (!active) return mode === 'create' ? undefined : [];
  return formData.time_slots.map(row => ({
    start_utc: row.start_utc,
    end_utc: row.end_utc,
    input_unit_price: row.input_unit_price,
    cached_input_unit_price:
      row.cached_input_unit_price.trim() === '' ? null : row.cached_input_unit_price,
    output_unit_price: row.output_unit_price,
    // Every day travels as NO days — the spelling of every window stored
    // before days existed, so an untouched window never reads as edited.
    ...(isEveryDay(row.weekdays) ? {} : { weekdays: [...row.weekdays].sort((a, b) => a - b) }),
  }));
}

/** Map the API's slot list (or null for flat pricing) to editable rows. */
export function slotRowsFromModel(
  slots: TimeSlotPricePayload[] | null | undefined
): TimeSlotFormRow[] {
  return (slots ?? []).map(slot => ({
    start_utc: slot.start_utc,
    end_utc: slot.end_utc,
    input_unit_price: slot.input_unit_price,
    cached_input_unit_price: slot.cached_input_unit_price ?? '',
    output_unit_price: slot.output_unit_price,
    weekdays: slot.weekdays && slot.weekdays.length > 0 ? [...slot.weekdays] : [...ISO_WEEKDAYS],
  }));
}

/** Format a `Date.getTimezoneOffset()` value (minutes WEST of UTC) as a
 *  "UTC±HH:MM" label, so the admin can situate the UTC windows relative to
 *  their own clock. CEST (-120) → "UTC+02:00". */
export function utcOffsetLabel(offsetMinutes: number): string {
  const sign = offsetMinutes <= 0 ? '+' : '-';
  const absolute = Math.abs(offsetMinutes);
  const hours = String(Math.floor(absolute / 60)).padStart(2, '0');
  const minutes = String(absolute % 60).padStart(2, '0');
  return `UTC${sign}${hours}:${minutes}`;
}
