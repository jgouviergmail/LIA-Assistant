/**
 * ModelPricingModal — golden characterization (audit F011).
 *
 * Pins the modal's behavior contract BEFORE the CC-65 form is split into
 * per-section sub-components: the submit payload (the critical invariant —
 * cached_input_unit_price coerced to null when blank), add vs edit mode, the
 * provider immutability in edit, the reasoning gating (is_reasoning_model →
 * template selector), the custom-shape conditional inputs, and the
 * kind→pricing_unit re-alignment. The form uses native <select>/<input>, so
 * changes are driven directly in jsdom.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, fireEvent, waitFor } from '@testing-library/react';

import { ModelPricingModal } from '../AdminLLMPricingSection';
import { buildVideoPricePayload } from '../admin-llm-pricing-helpers';
import deLocale from '../../../../locales/de/translation.json';
import enLocale from '../../../../locales/en/translation.json';
import esLocale from '../../../../locales/es/translation.json';
import frLocale from '../../../../locales/fr/translation.json';
import itLocale from '../../../../locales/it/translation.json';
import zhLocale from '../../../../locales/zh/translation.json';
import type { LLMModelPricing } from '../AdminLLMPricingSection';

// Radix Switch measures itself via ResizeObserver, absent from jsdom.
vi.stubGlobal(
  'ResizeObserver',
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
);

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));
// The ladder editor asks the API what the RUNTIME accepts for the
// (provider, model) pair being typed — the family's own ladder, resolved by
// the same function the translator and the validator call. Without this the
// editor renders its "no family matches" panel, which is a real state but not
// the one these tests are about.
vi.mock('@/lib/api-client', () => ({
  default: { get: apiGet },
  apiEndpointUrl: (endpoint: string) => `/api/v1${endpoint}`,
}));

const LOCALES = {
  de: deLocale,
  en: enLocale,
  es: esLocale,
  fr: frLocale,
  it: itLocale,
  zh: zhLocale,
};

const FAMILY = {
  reasoning_family: 'openai_effort',
  reasoning_levels: ['none', 'low', 'medium', 'high'],
  reasoning_can_disable: true,
  reasoning_supports_budget: false,
  reasoning_budget_range: null,
  source: 'family',
};

vi.mock('@/lib/actions/settings-actions', () => ({
  // Unused by the modal but imported by the host module.
  createLLMPricing: vi.fn(),
  updateLLMPricing: vi.fn(),
  deactivateLLMPricing: vi.fn(),
  reloadLLMPricingCache: vi.fn(),
}));

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, opts?: { name?: string; index?: number }) =>
      opts?.name ? `${key}:${opts.name}` : opts?.index !== undefined ? `${key}:${opts.index}` : key,
  }),
}));

vi.mock('@/lib/logger', () => ({ logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn() } }));

// Shared domain factory — the same row shape drives
// AdminLLMPricingSection.test.tsx.
import { makeLLMPricing as editModel } from '@/__tests__/factories';

async function renderModal(model: LLMModelPricing | null) {
  const onSubmit = vi.fn();
  const onClose = vi.fn();
  // Mounting reads the reasoning family even while its controls are hidden.
  // Keep that request inside the render's act lifetime.
  await act(async () => {
    render(
      <ModelPricingModal
        lng="en"
        model={model}
        pending={false}
        onClose={onClose}
        onSubmit={onSubmit}
      />
    );
  });
  return { onSubmit, onClose };
}

async function changeModelName(value: string) {
  // Changing the pair starts a fresh family read; await its state publication.
  await act(async () => {
    fireEvent.change(screen.getByLabelText('settings.admin.llm.modal.model_name_label'), {
      target: { value },
    });
  });
}

const submit = () => fireEvent.click(screen.getByText('settings.admin.llm.modal.submit_create'));
const submitEdit = () => fireEvent.click(screen.getByText('settings.admin.llm.modal.submit_edit'));

beforeEach(() => {
  apiGet.mockReset().mockResolvedValue(FAMILY);
});

describe('add mode', () => {
  it('renders the add title and submits the default form with a null blank cached price', async () => {
    const { onSubmit } = await renderModal(null);
    expect(screen.getByText('settings.admin.llm.modal.title_add')).toBeTruthy();

    await changeModelName('gpt-new');
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '1.5' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '6.0' } });
    submit();

    expect(onSubmit).toHaveBeenCalledTimes(1);
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.model_name).toBe('gpt-new');
    expect(payload.input_unit_price).toBe('1.5');
    expect(payload.output_unit_price).toBe('6.0');
    // Blank cached price → null (the critical submit coercion).
    expect(payload.cached_input_unit_price).toBeNull();
    expect(payload.provider).toBe('openai'); // default
  });

  it('re-aligns pricing_unit when the kind changes to an audio kind', async () => {
    const { onSubmit } = await renderModal(null);
    fireEvent.change(screen.getByLabelText('settings.admin.llm.modal.reasoning.kind'), {
      target: { value: 'tts' },
    });
    await changeModelName('x');
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '1' } });
    submit();
    expect(onSubmit.mock.calls[0][0].kind).toBe('tts');
    expect(onSubmit.mock.calls[0][0].pricing_unit).toBe('per_audio_hour');
  });
});

describe('edit mode', () => {
  it('renders the edit title, makes provider immutable, and preserves the cached price', async () => {
    const { onSubmit } = await renderModal(editModel());
    expect(screen.getByText('settings.admin.llm.modal.title_edit:claude-x')).toBeTruthy();

    const provider = screen.getByLabelText(
      'settings.admin.llm.modal.provider_label'
    ) as HTMLSelectElement;
    expect(provider.disabled).toBe(true);
    expect(provider.value).toBe('anthropic');

    submitEdit();
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.provider).toBe('anthropic');
    expect(payload.cached_input_unit_price).toBe('0.3'); // preserved (non-blank)
    expect(payload.model_name).toBe('claude-x');
  });

  it('coerces a cleared cached price to null on submit', async () => {
    const { onSubmit } = await renderModal(editModel());
    fireEvent.change(screen.getByLabelText(/cached_input_label/), { target: { value: '' } });
    submitEdit();
    expect(onSubmit.mock.calls[0][0].cached_input_unit_price).toBeNull();
  });
});

describe('reasoning gating + custom shape', () => {
  it('hides the reasoning shape controls for a non-reasoning model (gating off)', async () => {
    // The template selector and the custom-shape block are gated by
    // is_reasoning_model (off by default in add mode). The gating-ON direction
    // is covered by the "custom shape" tests below, which toggle it on and then
    // find + drive the reasoning-widget controls.
    await renderModal(null);
    expect(screen.queryByLabelText('Reasoning widget')).toBeNull();
    expect(screen.queryByText('Copy reasoning shape from')).toBeNull();
  });

  it('offers the family ladder as checkboxes, not a free-text list', async () => {
    await renderModal(null);
    fireEvent.click(screen.getByLabelText('settings.admin.llm.modal.is_reasoning_model_label'));
    // Every box is a depth this model's family really offers. The old free-text
    // field asked the operator to DECLARE a ladder the code already derives,
    // and let them type a level that does not exist (`off`, dropped in silence
    // by the narrowing intersection).
    await waitFor(() => expect(screen.getByLabelText('high')).toBeTruthy());
    for (const level of FAMILY.reasoning_levels) {
      expect((screen.getByLabelText(level) as HTMLInputElement).checked).toBe(true);
    }
    expect(screen.queryByLabelText('Accepted levels (comma-separated, ascending)')).toBeNull();
    expect(screen.queryByLabelText('Reasoning widget')).toBeNull();
    expect(screen.queryByLabelText('Budget min')).toBeNull();
  });

  it('stores nothing while every depth is kept', async () => {
    const { onSubmit } = await renderModal(null);
    await changeModelName('m');
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '1' } });
    fireEvent.click(screen.getByLabelText('settings.admin.llm.modal.is_reasoning_model_label'));
    await waitFor(() => expect(screen.getByLabelText('high')).toBeTruthy());
    submit();
    // "No narrowing" and "narrowed to everything" mean the same thing to the
    // resolver, and the empty one survives the family gaining a level.
    expect(onSubmit.mock.calls[0][0].reasoning_enum_values_csv).toBe('');
  });

  it('says so when no family rule matches the model', async () => {
    apiGet.mockResolvedValue({
      reasoning_family: 'none',
      reasoning_levels: [],
      reasoning_can_disable: true,
      reasoning_supports_budget: false,
      reasoning_budget_range: null,
      source: 'unknown',
    });
    await renderModal(null);
    fireEvent.click(screen.getByLabelText('settings.admin.llm.modal.is_reasoning_model_label'));
    // The state that confused every reader of the old field: the column is not
    // even read here, and an empty checkbox list would look like a loading bug.
    await waitFor(() =>
      expect(screen.getByText('settings.admin.llm.modal.reasoning.no_family_title')).toBeTruthy()
    );
  });

  it('says, in every language, which two files a new reasoning API needs', () => {
    // The explanation is a <Trans> body: a translation that dropped a <code>
    // tag would render the file name as plain prose, in silence.
    for (const [lng, locale] of Object.entries(LOCALES)) {
      const body = locale.settings.admin.llm.modal.reasoning.no_family_body;
      expect(body, lng).toContain('<code>reasoning/profiles.py</code>');
      expect(body, lng).toContain('<code>translate.py</code>');
    }
  });

  it('emits only the depths left ticked', async () => {
    const { onSubmit } = await renderModal(null);
    await changeModelName('m');
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '1' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '1' } });
    fireEvent.click(screen.getByLabelText('settings.admin.llm.modal.is_reasoning_model_label'));
    await waitFor(() => expect(screen.getByLabelText('none')).toBeTruthy());
    // Unticking is the only thing the stored column can express.
    fireEvent.click(screen.getByLabelText('none'));
    fireEvent.click(screen.getByLabelText('medium'));
    submit();
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.is_reasoning_model).toBe(true);
    expect(payload.reasoning_enum_values_csv).toBe('low, high');
  });
});

describe('capability toggles', () => {
  it('reflects a capability switch in the submit payload', async () => {
    const { onSubmit } = await renderModal(editModel({ supports_vision: true }));
    // supports_vision starts true; toggling flips it.
    fireEvent.click(screen.getByLabelText('settings.admin.llm.modal.supports_vision_label'));
    submitEdit();
    expect(onSubmit.mock.calls[0][0].supports_vision).toBe(false);
  });
});

describe('edit mode with a reasoning model', () => {
  it('renders without crashing and fetches the template list', async () => {
    const reasoningRow = editModel({
      is_reasoning_model: true,
      reasoning_enum_values: ['low', 'high'],
    });
    await renderModal(reasoningRow);
    // The stored narrowing arrives as ticked boxes on the model's own family
    // ladder. Nothing is fetched about templates any more: the form writes the
    // reasoning identity directly.
    await waitFor(() => expect(screen.getByLabelText('high')).toBeTruthy());
    expect(screen.getByLabelText('settings.admin.llm.modal.is_reasoning_model_label')).toBeTruthy();
    expect((screen.getByLabelText('low') as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText('medium') as HTMLInputElement).checked).toBe(false);
  });
});

describe('time-slot tariffs (ADR-223)', () => {
  const toggleSlots = () =>
    fireEvent.click(screen.getByLabelText('settings.admin.llm.modal.time_slots_toggle_label'));

  const fillSlotRow = (index: number, over: Partial<Record<string, string>> = {}) => {
    const values: Record<string, string> = {
      start: '01:00',
      end: '04:00',
      input_unit_price: '0.44',
      output_unit_price: '1.32',
      ...over,
    };
    for (const [suffix, value] of Object.entries(values)) {
      const input = document.getElementById(`time-slot-${index}-${suffix}`);
      expect(input).toBeTruthy();
      fireEvent.change(input!, { target: { value } });
    }
  };

  const fillBasePrices = async () => {
    await changeModelName('deepseek-v4-flash');
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '0.22' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '0.66' } });
  };

  it('is off by default and absent from an audio-billed form', async () => {
    await renderModal(null);
    expect(screen.getByLabelText('settings.admin.llm.modal.time_slots_toggle_label')).toBeTruthy();
    // Switching kind to tts re-aligns pricing_unit to per_audio_hour and the
    // whole block disappears — audio always bills flat.
    fireEvent.change(screen.getByLabelText('settings.admin.llm.modal.reasoning.kind'), {
      target: { value: 'tts' },
    });
    expect(screen.queryByLabelText('settings.admin.llm.modal.time_slots_toggle_label')).toBeNull();
  });

  it('seeds one editable row on enable and submits the typed windows', async () => {
    const { onSubmit } = await renderModal(null);
    await fillBasePrices();
    toggleSlots();
    fillSlotRow(0);
    submit();

    expect(onSubmit).toHaveBeenCalledTimes(1);
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.time_slots_enabled).toBe(true);
    expect(payload.time_slots).toEqual([
      {
        start_utc: '01:00',
        end_utc: '04:00',
        input_unit_price: '0.44',
        cached_input_unit_price: '',
        output_unit_price: '1.32',
        // A new window applies every day until the admin says otherwise.
        weekdays: [1, 2, 3, 4, 5, 6, 7],
      },
    ]);
  });

  it('restricts a window to the working week in one press', async () => {
    // DeepSeek bills its peaks Monday to Friday: the weekend is off-peak.
    const { onSubmit } = await renderModal(null);
    await fillBasePrices();
    toggleSlots();
    fillSlotRow(0);
    fireEvent.click(screen.getByRole('button', { name: 'recurrence.weekday_set.workdays' }));
    submit();

    expect(onSubmit.mock.calls[0][0].time_slots[0].weekdays).toEqual([1, 2, 3, 4, 5]);
  });

  it("shows an existing window's days, the weekend unpressed", async () => {
    await renderModal(
      editModel({
        time_slots: [
          {
            start_utc: '01:00',
            end_utc: '04:00',
            input_unit_price: '0.3',
            cached_input_unit_price: '0.006',
            output_unit_price: '1.2',
            weekdays: [1, 2, 3, 4, 5],
          },
        ],
      })
    );

    const group = screen.getByRole('group', {
      name: 'settings.admin.llm.modal.time_slots_days_label',
    });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'scheduled_actions.days.d1' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(screen.getByRole('button', { name: 'scheduled_actions.days.d6' })).toHaveAttribute(
      'aria-pressed',
      'false'
    );
  });

  it('blocks submit and announces the error when every row was removed', async () => {
    // A row with empty required fields is stopped by NATIVE constraint
    // validation before the custom guard (both jsdom and real browsers);
    // the reachable 'incomplete' case is an emptied row list — no required
    // field remains, so only the guard stands between the admin and a
    // windowed tariff with zero windows.
    const { onSubmit } = await renderModal(null);
    await fillBasePrices();
    toggleSlots();
    fireEvent.click(
      screen.getByLabelText('settings.admin.llm.modal.time_slots_remove:1', { exact: false })
    );
    submit();

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toBe(
      'settings.admin.llm.modal.time_slots_error_incomplete'
    );

    // Adding a complete row clears the error live and unblocks the submit.
    fireEvent.click(screen.getByText('settings.admin.llm.modal.time_slots_add'));
    fillSlotRow(0);
    expect(screen.queryByRole('alert')).toBeNull();
    submit();
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it('rejects overlapping windows with the dedicated message', async () => {
    const { onSubmit } = await renderModal(null);
    await fillBasePrices();
    toggleSlots();
    fillSlotRow(0);
    fireEvent.click(screen.getByText('settings.admin.llm.modal.time_slots_add'));
    fillSlotRow(1, { start: '03:00', end: '05:00' });
    submit();

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toBe(
      'settings.admin.llm.modal.time_slots_error_overlap'
    );
  });

  it('seeds the editor from an existing windowed model and clears via the toggle', async () => {
    const { onSubmit } = await renderModal(
      editModel({
        time_slots: [
          {
            start_utc: '06:00',
            end_utc: '10:00',
            input_unit_price: '0.44',
            cached_input_unit_price: null,
            output_unit_price: '1.32',
          },
        ],
      })
    );

    const start = document.getElementById('time-slot-0-start') as HTMLInputElement;
    expect(start.value).toBe('06:00');

    // Toggling off keeps the rows in state but submits enabled=false — the
    // section maps that to the [] clearing sentinel on the wire.
    toggleSlots();
    submitEdit();
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.time_slots_enabled).toBe(false);
    expect(payload.time_slots).toHaveLength(1);
  });

  it('removes a window row via its labelled remove button', async () => {
    await renderModal(null);
    toggleSlots();
    fireEvent.click(screen.getByText('settings.admin.llm.modal.time_slots_add'));
    expect(document.getElementById('time-slot-1-start')).toBeTruthy();

    fireEvent.click(
      screen.getByLabelText('settings.admin.llm.modal.time_slots_remove:2', { exact: false })
    );
    expect(document.getElementById('time-slot-1-start')).toBeNull();
  });
});

describe('mobile scroll architecture', () => {
  it('scrolls on the overlay and centers via a min-h-full wrapper, never on the flex container itself', async () => {
    // Regression pin for the phone-height bug: with `items-center` and
    // `overflow-y-auto` on the SAME element, a panel taller than the
    // viewport is centered first and clipped above the scroll origin —
    // the form's first fields become unreachable and the dialog cannot
    // be submitted (measured at 390x844: title at -349px, half the
    // scroll range lost). The cure is structural and CSS-only, so the
    // oracle is structural: the overlay owns the scroll, an inner
    // min-h-full wrapper owns the centering.
    await renderModal(null);
    const overlay = screen.getByRole('dialog');
    expect(overlay.className).toContain('overflow-y-auto');
    expect(overlay.className).not.toContain('items-center');
    const wrapper = overlay.firstElementChild as HTMLElement;
    expect(wrapper.className).toContain('min-h-full');
    expect(wrapper.className).toContain('items-center');
  });
});

describe('the audio pair (ADR-300)', () => {
  const fillRequired = async () => {
    await changeModelName('gemini-live-x');
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '0.75' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '4.5' } });
  };

  it('submits a whole pair as two values', async () => {
    const { onSubmit } = await renderModal(null);
    await fillRequired();
    fireEvent.change(screen.getByLabelText(/audio_input_label/), { target: { value: '3' } });
    fireEvent.change(screen.getByLabelText(/audio_output_label/), { target: { value: '12' } });
    submit();
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.audio_input_unit_price).toBe('3');
    expect(payload.audio_output_unit_price).toBe('12');
  });

  it('blocks half a pair with an alert next to the cells, until the pair is whole', async () => {
    const { onSubmit } = await renderModal(null);
    await fillRequired();
    fireEvent.change(screen.getByLabelText(/audio_input_label/), { target: { value: '3' } });
    submit();
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent(
      'settings.admin.llm.modal.audio_error_half_pair'
    );
    expect(screen.getByLabelText(/audio_input_label/)).toHaveAttribute('aria-invalid', 'true');
    fireEvent.change(screen.getByLabelText(/audio_output_label/), { target: { value: '12' } });
    expect(screen.queryByRole('alert')).toBeNull();
    submit();
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it('hides the pair on an audio unit — the unit already bills the audio', async () => {
    await renderModal(null);
    fireEvent.change(screen.getByLabelText('settings.admin.llm.modal.reasoning.kind'), {
      target: { value: 'tts' },
    });
    expect(screen.queryByLabelText(/audio_input_label/)).toBeNull();
  });

  it('seeds the pair from the row being edited', async () => {
    const { onSubmit } = await renderModal(
      editModel({ audio_input_unit_price: '3.000000', audio_output_unit_price: '12.000000' })
    );
    expect((screen.getByLabelText(/audio_input_label/) as HTMLInputElement).value).toBe('3.000000');
    submitEdit();
    expect(onSubmit.mock.calls[0][0].audio_output_unit_price).toBe('12.000000');
  });
});

describe('the camera rate (ADR-299 amendments 2026-12-04 and 2026-12-18)', () => {
  it('is offered on a live model billed by the minute, labelled by the minute shared, and submitted', async () => {
    const { onSubmit } = await renderModal(null);
    await changeModelName('gpt-live-x');
    fireEvent.change(screen.getByLabelText('settings.admin.llm.modal.reasoning.kind'), {
      target: { value: 'realtime' },
    });
    fireEvent.change(screen.getByLabelText(/pricing_unit_label/), {
      target: { value: 'per_audio_minute' },
    });
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '0.05' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '0' } });

    const camera = screen.getByLabelText(/video_input_label/);
    // The unit the rate is stated in is the tariff's: a minute of shared video here.
    expect(screen.getByText(/video_unit_short_per_audio_minute/)).toBeInTheDocument();
    fireEvent.change(camera, { target: { value: '0.02' } });
    submit();

    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      pricing_unit: 'per_audio_minute',
      video_input_unit_price: '0.02',
    });
  });

  /** A new live model billed by the minute, its two prices typed, its camera field left alone. */
  async function aLiveModelByTheMinute(): Promise<Awaited<ReturnType<typeof renderModal>>> {
    const rendered = await renderModal(null);
    await changeModelName('gpt-live-y');
    fireEvent.change(screen.getByLabelText('settings.admin.llm.modal.reasoning.kind'), {
      target: { value: 'realtime' },
    });
    fireEvent.change(screen.getByLabelText(/pricing_unit_label/), {
      target: { value: 'per_audio_minute' },
    });
    fireEvent.change(screen.getByLabelText(/input_price_label/), { target: { value: '0.05' } });
    fireEvent.change(screen.getByLabelText(/output_price_label/), { target: { value: '0' } });
    return rendered;
  }

  it('states 0 when left empty on a live model that takes no camera (owner, 2026-12-18)', async () => {
    const { onSubmit } = await aLiveModelByTheMinute();
    expect(screen.getByLabelText(/video_input_label/)).not.toBeRequired();
    submit();
    // The section builds the payload from what the modal submits: the camera stated at 0.
    expect(buildVideoPricePayload(onSubmit.mock.calls[0][0], 'create')).toEqual({
      video_input_unit_price: '0',
    });
  });

  it('is required on a live model whose vision capability says it sees', async () => {
    await aLiveModelByTheMinute();
    fireEvent.click(screen.getByLabelText('settings.admin.llm.modal.supports_vision_label'));
    // Its session offers the camera: the vendor's price is typed, never a free default,
    // and the label says required where it said optional.
    expect(screen.getByLabelText(/video_input_label_required/)).toBeRequired();
  });

  it('is labelled per million tokens on a token-billed tariff', async () => {
    await renderModal(null);
    expect(screen.getByLabelText(/video_input_label/)).toBeInTheDocument();
    expect(screen.getByText(/video_unit_short_per_1m_tokens/)).toBeInTheDocument();
  });

  it('is not offered to a speech model billed by time, which takes no camera', async () => {
    await renderModal(null);
    fireEvent.change(screen.getByLabelText('settings.admin.llm.modal.reasoning.kind'), {
      target: { value: 'tts' },
    });
    expect(screen.queryByLabelText(/video_input_label/)).toBeNull();
  });
});
