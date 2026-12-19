/**
 * Pure unit tests for the LLM admin Pricing form helpers.
 *
 * These verify the Template/Custom XOR construction logic, the CSV
 * round-trip, and the fingerprint comparison used at edit time. They
 * mirror the backend's
 * ``apps/api/tests/unit/domains/llm/test_schemas_reasoning.py`` and
 * ``test_service_helpers.py`` for cross-stack consistency.
 */

import { describe, it, expect } from 'vitest';

import {
  buildReasoningSamplingPayload,
  buildTimeSlotsPayload,
  formatEnumValuesCsv,
  parseEnumValuesCsv,
  slotRowsFromModel,
  utcOffsetLabel,
  validateTimeSlotRows,
  buildAudioPricesPayload,
  buildCachedPriceUpdate,
  buildVideoPricePayload,
  videoRateApplies,
  videoRateRequired,
  validateAudioPair,
  buildToolCapacityCreate,
  buildToolCapacityUpdate,
  type ModelPricingFormData,
  type TimeSlotFormRow,
} from '@/components/settings/admin-llm-pricing-helpers';

const baseFormData: ModelPricingFormData = {
  provider: 'openai',
  model_name: 'test-model',
  max_input_tokens: 1000,
  max_output_tokens: 200,
  supports_tools: true,
  supports_structured_output: true,
  supports_strict_mode: false,
  supports_streaming: true,
  supports_vision: false,
  supports_deferred_tools: false,
  max_tools: '',
  kind: 'chat',
  is_reasoning_model: false,
  reasoning_enum_values_csv: '',
  reasoning_doc_i18n_key: '',
  supports_temperature: true,
  supports_top_p: true,
  supports_frequency_penalty: true,
  supports_presence_penalty: true,
  pricing_unit: 'per_1m_tokens',
  input_unit_price: '1.0',
  cached_input_unit_price: null,
  output_unit_price: '3.0',
  audio_input_unit_price: '',
  audio_output_unit_price: '',
  video_input_unit_price: '',
  time_slots_enabled: false,
  time_slots: [],
};

describe('parseEnumValuesCsv', () => {
  it('splits a comma-separated list and trims whitespace', () => {
    expect(parseEnumValuesCsv('low, medium, high')).toEqual(['low', 'medium', 'high']);
  });

  it('returns null for empty input', () => {
    expect(parseEnumValuesCsv('')).toBeNull();
  });

  it('returns null for whitespace-only input', () => {
    expect(parseEnumValuesCsv('   ')).toBeNull();
    expect(parseEnumValuesCsv(', , ,')).toBeNull();
  });

  it('drops empty fragments (trailing commas, doubles)', () => {
    expect(parseEnumValuesCsv('low,,medium,')).toEqual(['low', 'medium']);
  });

  it('preserves order', () => {
    expect(parseEnumValuesCsv('high,low,medium')).toEqual(['high', 'low', 'medium']);
  });
});

describe('formatEnumValuesCsv', () => {
  it('joins with ", " for readability', () => {
    expect(formatEnumValuesCsv(['low', 'medium', 'high'])).toBe('low, medium, high');
  });

  it('returns empty string for null', () => {
    expect(formatEnumValuesCsv(null)).toBe('');
  });

  it('returns empty string for undefined', () => {
    expect(formatEnumValuesCsv(undefined)).toBe('');
  });

  it('round-trips with parseEnumValuesCsv (order preserved)', () => {
    const original = ['minimal', 'low', 'medium', 'high'];
    expect(parseEnumValuesCsv(formatEnumValuesCsv(original))).toEqual(original);
  });
});

describe('buildReasoningSamplingPayload — non-reasoning branch', () => {
  it('asks for clearing rather than sending an empty ladder', () => {
    const payload = buildReasoningSamplingPayload({
      ...baseFormData,
      is_reasoning_model: false,
      // A ladder typed before the toggle was turned off must not survive it.
      reasoning_enum_values_csv: 'low, high',
    });
    expect(payload.is_reasoning_model).toBe(false);
    expect(payload.clear_reasoning_enum_values).toBe(true);
    expect(payload.reasoning_enum_values).toBeUndefined();
  });

  it('always-explicit fields pass through (kind + sampling caps + doc_i18n_key)', () => {
    const payload = buildReasoningSamplingPayload({
      ...baseFormData,
      is_reasoning_model: false,
      kind: 'image',
      supports_temperature: false,
      supports_top_p: false,
      supports_frequency_penalty: false,
      supports_presence_penalty: false,
      reasoning_doc_i18n_key: 'custom_key',
    });
    expect(payload.kind).toBe('image');
    expect(payload.supports_temperature).toBe(false);
    expect(payload.supports_top_p).toBe(false);
    expect(payload.supports_frequency_penalty).toBe(false);
    expect(payload.supports_presence_penalty).toBe(false);
    expect(payload.reasoning_doc_i18n_key).toBe('custom_key');
  });

  it('trims whitespace and converts an empty doc_i18n_key to null', () => {
    const payload = buildReasoningSamplingPayload({
      ...baseFormData,
      reasoning_doc_i18n_key: '   ',
    });
    expect(payload.reasoning_doc_i18n_key).toBeNull();
  });
});

describe('buildReasoningSamplingPayload — the ladder', () => {
  it('sends the depths left ticked', () => {
    const payload = buildReasoningSamplingPayload({
      ...baseFormData,
      is_reasoning_model: true,
      reasoning_enum_values_csv: 'low, high',
    });
    expect(payload.is_reasoning_model).toBe(true);
    expect(payload.reasoning_enum_values).toEqual(['low', 'high']);
    expect(payload.clear_reasoning_enum_values).toBeUndefined();
  });

  it('asks for CLEARING when every depth is kept, never a bare null', () => {
    // A null is dropped in transit: the update path builds its change-set
    // with exclude_none, so re-ticking everything would leave the previous
    // restriction in place — a ladder that cannot be widened back.
    const payload = buildReasoningSamplingPayload({
      ...baseFormData,
      is_reasoning_model: true,
      reasoning_enum_values_csv: '',
    });
    expect(payload.clear_reasoning_enum_values).toBe(true);
    expect(payload.reasoning_enum_values).toBeUndefined();
  });

  it('a non-reasoning model clears the ladder too', () => {
    const payload = buildReasoningSamplingPayload({
      ...baseFormData,
      is_reasoning_model: false,
      reasoning_enum_values_csv: 'low, high',
    });
    expect(payload.is_reasoning_model).toBe(false);
    expect(payload.clear_reasoning_enum_values).toBe(true);
  });

  it('always-explicit fields pass through', () => {
    const payload = buildReasoningSamplingPayload({
      ...baseFormData,
      is_reasoning_model: true,
      reasoning_enum_values_csv: 'high',
      kind: 'chat',
      supports_temperature: false,
      reasoning_doc_i18n_key: '  openai_effort  ',
    });
    expect(payload.kind).toBe('chat');
    expect(payload.supports_temperature).toBe(false);
    expect(payload.reasoning_doc_i18n_key).toBe('openai_effort');
  });
});

// ============================================================================
// Time-slot tariffs (ADR-223) — client-side mirror of the backend rules.
// Server stays authoritative; these helpers exist for immediate feedback.
// ============================================================================

const PEAK_ROW: TimeSlotFormRow = {
  start_utc: '01:00',
  end_utc: '04:00',
  input_unit_price: '0.44',
  cached_input_unit_price: '0.014',
  output_unit_price: '1.32',
  weekdays: [1, 2, 3, 4, 5, 6, 7],
};
const SECOND_ROW: TimeSlotFormRow = { ...PEAK_ROW, start_utc: '06:00', end_utc: '10:00' };
const WORKDAYS = [1, 2, 3, 4, 5];

function slotsForm(over: Partial<ModelPricingFormData> = {}): ModelPricingFormData {
  return {
    ...baseFormData,
    pricing_unit: 'per_1m_tokens',
    time_slots_enabled: true,
    time_slots: [PEAK_ROW, SECOND_ROW],
    ...over,
  };
}

describe('validateTimeSlotRows', () => {
  it('accepts the DeepSeek-shaped two-window tariff', () => {
    expect(validateTimeSlotRows([PEAK_ROW, SECOND_ROW])).toBeNull();
  });

  it('accepts adjacent and midnight-wrapping windows', () => {
    expect(
      validateTimeSlotRows([
        { ...PEAK_ROW, start_utc: '22:00', end_utc: '02:00' },
        { ...PEAK_ROW, start_utc: '02:00', end_utc: '05:00' },
      ])
    ).toBeNull();
  });

  it('flags an empty slot list', () => {
    expect(validateTimeSlotRows([])).toBe('incomplete');
  });

  it('flags missing hours or prices as incomplete', () => {
    expect(validateTimeSlotRows([{ ...PEAK_ROW, start_utc: '' }])).toBe('incomplete');
    expect(validateTimeSlotRows([{ ...PEAK_ROW, input_unit_price: '' }])).toBe('incomplete');
    expect(validateTimeSlotRows([{ ...PEAK_ROW, output_unit_price: '' }])).toBe('incomplete');
  });

  it('treats a blank cached price as complete (caching unsupported)', () => {
    expect(validateTimeSlotRows([{ ...PEAK_ROW, cached_input_unit_price: '' }])).toBeNull();
  });

  it('flags negative prices', () => {
    expect(validateTimeSlotRows([{ ...PEAK_ROW, input_unit_price: '-1' }])).toBe('incomplete');
  });

  it('flags zero-length windows', () => {
    expect(validateTimeSlotRows([{ ...PEAK_ROW, end_utc: '01:00' }])).toBe('zero_length');
  });

  it('flags overlaps, including across midnight', () => {
    expect(
      validateTimeSlotRows([PEAK_ROW, { ...PEAK_ROW, start_utc: '03:00', end_utc: '05:00' }])
    ).toBe('overlap');
    expect(
      validateTimeSlotRows([
        { ...PEAK_ROW, start_utc: '22:00', end_utc: '02:00' },
        { ...PEAK_ROW, start_utc: '01:00', end_utc: '03:00' },
      ])
    ).toBe('overlap');
  });

  // DeepSeek bills its peak windows Monday to Friday: a window may apply on
  // some UTC days only — the day it STARTS on, as the backend reads it.
  it('accepts the same hours on disjoint days', () => {
    expect(
      validateTimeSlotRows([
        { ...PEAK_ROW, weekdays: WORKDAYS },
        { ...PEAK_ROW, input_unit_price: '0.22', weekdays: [6, 7] },
      ])
    ).toBeNull();
  });

  it('flags the same hours on a shared day', () => {
    expect(
      validateTimeSlotRows([
        { ...PEAK_ROW, weekdays: WORKDAYS },
        { ...PEAK_ROW, start_utc: '02:00', weekdays: [5, 6] },
      ])
    ).toBe('overlap');
  });

  it('carries a window running past midnight into the next day', () => {
    const fridayNight = { ...PEAK_ROW, start_utc: '22:00', end_utc: '02:00', weekdays: [5] };
    const early = { ...PEAK_ROW, start_utc: '01:00', end_utc: '03:00' };
    expect(validateTimeSlotRows([fridayNight, { ...early, weekdays: [6] }])).toBe('overlap');
    expect(validateTimeSlotRows([fridayNight, { ...early, weekdays: [5] }])).toBeNull();
  });

  it('wraps Sunday night into Monday', () => {
    expect(
      validateTimeSlotRows([
        { ...PEAK_ROW, start_utc: '22:00', end_utc: '02:00', weekdays: [7] },
        { ...PEAK_ROW, start_utc: '00:00', end_utc: '01:00', weekdays: [1] },
      ])
    ).toBe('overlap');
  });

  it('flags a window that applies on no day as incomplete', () => {
    expect(validateTimeSlotRows([{ ...PEAK_ROW, weekdays: [] }])).toBe('incomplete');
  });
});

describe('buildTimeSlotsPayload', () => {
  it('maps enabled rows to the wire payload with blank cached prices as null', () => {
    const payload = buildTimeSlotsPayload(
      slotsForm({ time_slots: [{ ...PEAK_ROW, cached_input_unit_price: '' }] }),
      'update'
    );
    expect(payload).toEqual([
      {
        start_utc: '01:00',
        end_utc: '04:00',
        input_unit_price: '0.44',
        cached_input_unit_price: null,
        output_unit_price: '1.32',
      },
    ]);
  });

  it('sends the days of a restricted window, sorted', () => {
    const payload = buildTimeSlotsPayload(
      slotsForm({ time_slots: [{ ...PEAK_ROW, weekdays: [5, 1, 3] }] }),
      'update'
    );
    expect(payload?.[0].weekdays).toEqual([1, 3, 5]);
  });

  it('sends no days for an every-day window, like the rows stored before days existed', () => {
    const payload = buildTimeSlotsPayload(slotsForm(), 'update');
    expect(payload?.every(slot => !('weekdays' in slot))).toBe(true);
  });

  it('omits the field at create time when disabled (flat pricing)', () => {
    expect(
      buildTimeSlotsPayload(slotsForm({ time_slots_enabled: false }), 'create')
    ).toBeUndefined();
  });

  it('sends the [] clearing sentinel at update time when disabled', () => {
    expect(buildTimeSlotsPayload(slotsForm({ time_slots_enabled: false }), 'update')).toEqual([]);
  });

  it('never sends slots for an audio-billed unit', () => {
    expect(
      buildTimeSlotsPayload(slotsForm({ pricing_unit: 'per_audio_hour' }), 'create')
    ).toBeUndefined();
    expect(buildTimeSlotsPayload(slotsForm({ pricing_unit: 'per_audio_hour' }), 'update')).toEqual(
      []
    );
  });
});

describe('slotRowsFromModel', () => {
  it('round-trips the API response into editable rows', () => {
    const rows = slotRowsFromModel([
      {
        start_utc: '01:00',
        end_utc: '04:00',
        input_unit_price: '0.44',
        cached_input_unit_price: null,
        output_unit_price: '1.32',
      },
    ]);
    expect(rows).toEqual([{ ...PEAK_ROW, cached_input_unit_price: '' }]);
  });

  it("reads a restricted window's days, and every day when the API sends none", () => {
    const window = {
      start_utc: '01:00',
      end_utc: '04:00',
      input_unit_price: '0.3',
      cached_input_unit_price: null,
      output_unit_price: '1.2',
    };
    const rows = slotRowsFromModel([
      { ...window, weekdays: WORKDAYS },
      { ...window, weekdays: null },
      window,
    ]);
    expect(rows.map(row => row.weekdays)).toEqual([
      WORKDAYS,
      [1, 2, 3, 4, 5, 6, 7],
      [1, 2, 3, 4, 5, 6, 7],
    ]);
  });

  it('maps a flat-priced model to no rows', () => {
    expect(slotRowsFromModel(null)).toEqual([]);
    expect(slotRowsFromModel(undefined)).toEqual([]);
  });
});

describe('utcOffsetLabel', () => {
  it('formats positive, negative and zero offsets', () => {
    // getTimezoneOffset returns minutes WEST of UTC (CEST = -120).
    expect(utcOffsetLabel(-120)).toBe('UTC+02:00');
    expect(utcOffsetLabel(300)).toBe('UTC-05:00');
    expect(utcOffsetLabel(0)).toBe('UTC+00:00');
    expect(utcOffsetLabel(-330)).toBe('UTC+05:30');
  });
});

// ---------------------------------------------------------------------------
// The audio pair (ADR-300) and the cached price's clearing
// ---------------------------------------------------------------------------

describe('validateAudioPair', () => {
  it('accepts no pair and a whole pair', () => {
    expect(validateAudioPair(baseFormData)).toBeNull();
    expect(
      validateAudioPair({
        ...baseFormData,
        audio_input_unit_price: '3',
        audio_output_unit_price: '12',
      })
    ).toBeNull();
  });

  it('refuses half a pair', () => {
    expect(validateAudioPair({ ...baseFormData, audio_input_unit_price: '3' })).toBe('half_pair');
    expect(validateAudioPair({ ...baseFormData, audio_output_unit_price: ' 12 ' })).toBe(
      'half_pair'
    );
  });

  it('ignores the cells on an audio unit (they are not shown)', () => {
    expect(
      validateAudioPair({
        ...baseFormData,
        pricing_unit: 'per_audio_minute',
        audio_input_unit_price: '3',
      })
    ).toBeNull();
  });
});

describe('buildAudioPricesPayload', () => {
  const paired = { ...baseFormData, audio_input_unit_price: '3', audio_output_unit_price: '12' };

  it('sends a whole pair as two values, in both modes', () => {
    const expected = { audio_input_unit_price: '3', audio_output_unit_price: '12' };
    expect(buildAudioPricesPayload(paired, 'create')).toEqual(expected);
    expect(buildAudioPricesPayload(paired, 'update')).toEqual(expected);
  });

  it('sends nothing on create and the explicit clearing on update when empty', () => {
    expect(buildAudioPricesPayload(baseFormData, 'create')).toEqual({});
    expect(buildAudioPricesPayload(baseFormData, 'update')).toEqual({ clear_audio_prices: true });
  });

  it('never sends the pair on an audio unit — the unit already bills the audio', () => {
    const minute = { ...paired, pricing_unit: 'per_audio_minute' as const };
    expect(buildAudioPricesPayload(minute, 'create')).toEqual({});
    expect(buildAudioPricesPayload(minute, 'update')).toEqual({ clear_audio_prices: true });
  });
});

describe('buildVideoPricePayload', () => {
  const seeing = { ...baseFormData, video_input_unit_price: '1' };

  it('sends the image rate typed, in both modes', () => {
    expect(buildVideoPricePayload(seeing, 'create')).toEqual({ video_input_unit_price: '1' });
    expect(buildVideoPricePayload(seeing, 'update')).toEqual({ video_input_unit_price: '1' });
  });

  it('sends nothing on create and the explicit clearing on update when emptied', () => {
    // An omitted rate would INHERIT the current row's: the emptied cell must say clear.
    expect(buildVideoPricePayload(baseFormData, 'create')).toEqual({});
    expect(buildVideoPricePayload(baseFormData, 'update')).toEqual({ clear_video_price: true });
  });

  it('sends a live model rate typed on a time unit: the minute of shared video (2026-12-18)', () => {
    const minute = {
      ...baseFormData,
      kind: 'realtime' as const,
      pricing_unit: 'per_audio_minute' as const,
      video_input_unit_price: '0.02',
    };
    expect(buildVideoPricePayload(minute, 'create')).toEqual({ video_input_unit_price: '0.02' });
    // An update restates it in the form's unit: never inherited across a change of unit.
    expect(buildVideoPricePayload(minute, 'update')).toEqual({ video_input_unit_price: '0.02' });
    // Emptied on a model that sees, the rate is taken back: its session offers no camera
    // rather than a free one (the form requires it there).
    const emptied = { ...minute, supports_vision: true, video_input_unit_price: '' };
    expect(videoRateRequired(emptied)).toBe(true);
    expect(buildVideoPricePayload(emptied, 'update')).toEqual({ clear_video_price: true });
  });

  it('prices at 0 the camera of a live model that takes none, left empty (owner, 2026-12-18)', () => {
    const blind = {
      ...baseFormData,
      kind: 'realtime' as const,
      pricing_unit: 'per_audio_minute' as const,
      supports_vision: false,
      video_input_unit_price: '',
    };
    expect(videoRateRequired(blind)).toBe(false);
    expect(buildVideoPricePayload(blind, 'create')).toEqual({ video_input_unit_price: '0' });
    expect(buildVideoPricePayload(blind, 'update')).toEqual({ video_input_unit_price: '0' });
    // A chat model that sees bills its images at its input rate unless one is typed.
    expect(videoRateRequired({ ...baseFormData, supports_vision: true })).toBe(false);
  });

  it('never stores a rate on a speech model billed by time: it takes no camera', () => {
    const transcription = {
      ...baseFormData,
      kind: 'audio' as const,
      pricing_unit: 'per_audio_minute' as const,
      video_input_unit_price: '0.02',
    };
    expect(videoRateApplies(transcription)).toBe(false);
    expect(buildVideoPricePayload(transcription, 'create')).toEqual({});
    expect(buildVideoPricePayload(transcription, 'update')).toEqual({ clear_video_price: true });
    // A token-billed tariff keeps the image rate it has always been offered.
    expect(videoRateApplies(baseFormData)).toBe(true);
  });
});

describe('buildCachedPriceUpdate', () => {
  it('sends the value when typed', () => {
    expect(buildCachedPriceUpdate({ ...baseFormData, cached_input_unit_price: '0.3' })).toEqual({
      cached_input_unit_price: '0.3',
    });
  });

  it('sends the explicit clearing when emptied — a null would be dropped server-side', () => {
    expect(buildCachedPriceUpdate({ ...baseFormData, cached_input_unit_price: '' })).toEqual({
      clear_cached_input_price: true,
    });
    expect(buildCachedPriceUpdate({ ...baseFormData, cached_input_unit_price: null })).toEqual({
      clear_cached_input_price: true,
    });
  });
});

describe('tool capacity (ADR-404)', () => {
  it('sends deferred loading only for a tool-calling model of a provider with a mechanism', () => {
    const asked = { ...baseFormData, supports_deferred_tools: true };

    expect(
      buildToolCapacityCreate({ ...asked, provider: 'anthropic' }).supports_deferred_tools
    ).toBe(true);
    expect(buildToolCapacityCreate({ ...asked, provider: 'gemini' }).supports_deferred_tools).toBe(
      false
    );
    expect(
      buildToolCapacityCreate({ ...asked, supports_tools: false }).supports_deferred_tools
    ).toBe(false);
  });

  it('creates with no ceiling when the cell is empty, and with the typed one otherwise', () => {
    expect(buildToolCapacityCreate(baseFormData).max_tools).toBeNull();
    expect(buildToolCapacityCreate({ ...baseFormData, max_tools: ' 128 ' }).max_tools).toBe(128);
  });

  it('clears an emptied ceiling on update instead of sending a null the backend drops', () => {
    expect(buildToolCapacityUpdate(baseFormData)).toEqual({
      supports_deferred_tools: false,
      clear_max_tools: true,
    });
    expect(buildToolCapacityUpdate({ ...baseFormData, max_tools: '128' })).toEqual({
      supports_deferred_tools: false,
      max_tools: 128,
    });
  });
});
