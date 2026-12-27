/**
 * AdminLLMConfigSection — golden characterization of the LLM config dialog
 * (audit F011, target #2: LLMConfigDialog CC 86 + TTSProviderConfigBlock CC 30).
 *
 * These tests pin the EXACT current behavior BEFORE the dialog logic is
 * decomposed into pure helpers + sub-components. The critical pin is the
 * PATCH payload built on save: only fields differing from the type's defaults
 * are sent (override diff semantics), with provider_config stable-serialised
 * for TTS types.
 *
 * Harness: the exported section is rendered with useLLMConfig / useApiQuery /
 * i18n mocked (t = key). The dialog opens by clicking a type card. Radix
 * Selects are not driven here (jsdom pointer limitations) — provider/model
 * switch logic is covered by the pure-helper unit tests after extraction.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import AdminLLMConfigSection from '../AdminLLMConfigSection';
import type {
  LLMAgentConfig,
  LLMModelKind,
  LLMTypeConfig,
  ModelCapabilities,
  PowerTier,
  ProviderKeyStatus,
  ProviderModelsMetadata,
} from '@/types/llm-config';

// --- mocks -----------------------------------------------------------------

const updateConfig = vi.hoisted(() => vi.fn());
const resetConfig = vi.hoisted(() => vi.fn());
const llmConfigState = vi.hoisted(() => ({ current: {} as Record<string, unknown> }));

vi.mock('@/hooks/useLLMConfig', () => ({
  useLLMConfig: () => llmConfigState.current,
}));

// Dialog-side queries (ollama models, TTS voices): inert by default —
// voicesData null → voice pickers fall back to free-text inputs. A test may
// publish a payload for one URL (the live Ollama listing, ADR-267).
const apiQueryState = vi.hoisted(() => ({ current: {} as Record<string, unknown> }));

// What each dialog query was asked with, by URL — its params and whether it ran.
const apiQueryCalls = vi.hoisted(() => ({
  current: {} as Record<string, { params?: Record<string, unknown>; enabled?: boolean }>,
}));

vi.mock('@/hooks/useApiQuery', () => ({
  useApiQuery: (url: string, options?: { params?: Record<string, unknown>; enabled?: boolean }) => {
    apiQueryCalls.current[url] = { params: options?.params, enabled: options?.enabled };
    return apiQueryState.current[url] ?? { data: null, loading: false };
  },
}));

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

// The shared Fish Audio pins are acts of their own (ADR-345 amendment 2026-10-14).
const apiClientMock = vi.hoisted(() => ({ put: vi.fn(), delete: vi.fn() }));
vi.mock('@/lib/api-client', () => ({
  default: apiClientMock,
  ApiError: class ApiError extends Error {},
  apiEndpointUrl: (path: string) => path,
}));

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
}));

// --- fixtures ----------------------------------------------------------------

const CAPS_FULL: ModelCapabilities = {
  model_id: 'gpt-test',
  kind: 'chat',
  max_output_tokens: 4096,
  vouched_max_output_tokens: null,
  supports_tools: true,
  supports_structured_output: true,
  supports_vision: false,
  is_reasoning_model: false,
  reasoning_family: 'none',
  reasoning_levels: [],
  reasoning_can_disable: true,
  reasoning_supports_budget: false,
  reasoning_supports_exclude: false,
  reasoning_budget_range: null,
  reasoning_doc_i18n_key: null,
  supports_temperature: true,
  supports_top_p: true,
  supports_frequency_penalty: true,
  supports_presence_penalty: true,
  cost_input: null,
  cost_output: null,
};

const CAPS_NO_SAMPLING: ModelCapabilities = {
  ...CAPS_FULL,
  model_id: 'o-strict',
  supports_temperature: false,
  supports_top_p: false,
  supports_frequency_penalty: false,
  supports_presence_penalty: false,
};

const CAPS_ANTHROPIC: ModelCapabilities = {
  ...CAPS_FULL,
  model_id: 'claude-test',
  is_reasoning_model: true,
  reasoning_family: 'anthropic_adaptive',
  reasoning_levels: ['none', 'low', 'medium', 'high', 'max'],
};

const CAPS_TTS_EDGE: ModelCapabilities = { ...CAPS_FULL, model_id: 'edge-tts', kind: 'tts' };
const CAPS_TTS_11L: ModelCapabilities = { ...CAPS_FULL, model_id: 'eleven_v3', kind: 'tts' };

function agentCfg(overrides: Partial<LLMAgentConfig> = {}): LLMAgentConfig {
  return {
    provider: 'openai',
    provider_config: '',
    model: 'gpt-test',
    temperature: 0.7,
    top_p: 1,
    frequency_penalty: 0,
    presence_penalty: 0,
    max_tokens: 1000,
    timeout_seconds: null,
    reasoning_effort: null,
    context_window: null,
    ...overrides,
  };
}

/** Overrides are typed: an untyped `{}` let a test keep feeding a reasoning
 * shape the API had stopped accepting, and stay green (apps/web/CLAUDE.md —
 * "builders take Partial<Props> and return the declared type"). */
interface TypeConfigOptions {
  effective?: Partial<LLMAgentConfig>;
  defaults?: Partial<LLMAgentConfig>;
  isOverridden?: boolean;
  requiredKind?: LLMModelKind;
  requiredCapabilities?: string[];
  category?: string;
  powerTier?: PowerTier | null;
}

function typeConfig(
  llmType: string,
  displayName: string,
  {
    effective = {},
    defaults = {},
    isOverridden = false,
    requiredKind = 'chat',
    requiredCapabilities = [],
    category = 'pipeline',
    powerTier = null,
  }: TypeConfigOptions = {}
): LLMTypeConfig {
  return {
    llm_type: llmType,
    info: {
      llm_type: llmType,
      display_name: displayName,
      category,
      description_key: `desc.${llmType}`,
      required_capabilities: requiredCapabilities,
      power_tier: powerTier,
      required_kind: requiredKind,
    },
    effective: agentCfg(effective),
    overrides: {},
    defaults: agentCfg(defaults),
    is_overridden: isOverridden,
  };
}

const PROVIDERS: ProviderKeyStatus[] = [];

function setLLMConfigMock(
  configs: LLMTypeConfig[],
  providers: Record<string, ModelCapabilities[]>,
  liveCatalogues: ProviderModelsMetadata['live_catalogues'] = {}
) {
  llmConfigState.current = {
    configs,
    providers: PROVIDERS,
    metadata: { providers, live_catalogues: liveCatalogues },
    loading: false,
    updatingConfig: false,
    updatingKey: false,
    updateConfig,
    resetConfig,
    updateProviderKey: vi.fn(),
    deleteProviderKey: vi.fn(),
  };
}

const METADATA = {
  openai: [CAPS_FULL, CAPS_NO_SAMPLING],
  anthropic: [CAPS_ANTHROPIC],
  edge: [CAPS_TTS_EDGE],
  elevenlabs: [CAPS_TTS_11L],
};

function renderSection(configs: LLMTypeConfig[]) {
  setLLMConfigMock(configs, METADATA);
  return render(<AdminLLMConfigSection lng="en" />);
}

async function openDialog(cardName: string) {
  fireEvent.click(screen.getByText(cardName));
  await waitFor(() => expect(screen.getByRole('dialog')).toBeTruthy());
  return screen.getByRole('dialog');
}

beforeEach(() => {
  updateConfig.mockReset().mockResolvedValue(undefined);
  resetConfig.mockReset().mockResolvedValue(undefined);
  apiQueryState.current = {};
  apiQueryCalls.current = {};
});

// --- cards -------------------------------------------------------------------

describe('type cards', () => {
  it('renders each config as a card with its override state badge', () => {
    renderSection([
      typeConfig('router', 'Router'),
      typeConfig('planner', 'Planner', { isOverridden: true }),
    ]);
    expect(screen.getByText('Router')).toBeTruthy();
    expect(screen.getByText('Planner')).toBeTruthy();
    expect(screen.getAllByText('settings.admin.llmConfig.types.default')).toHaveLength(1);
    expect(screen.getAllByText('settings.admin.llmConfig.types.overridden')).toHaveLength(1);
  });

  it('tints each card by the power its slot declares, and none where it declares none', () => {
    renderSection([
      typeConfig('planner', 'Planner', { powerTier: 'low' }),
      typeConfig('briefing', 'Briefing', { powerTier: 'medium' }),
      typeConfig('response', 'Response', { powerTier: 'high' }),
      typeConfig('jev_execution_mode', 'Execution mode', { powerTier: null }),
    ]);
    const tint = (name: string) => screen.getByText(name).closest('[role="button"]')?.className;

    expect(tint('Planner')).toContain('bg-success/5');
    expect(tint('Briefing')).toContain('bg-primary/5');
    expect(tint('Response')).toContain('bg-destructive/5');
    expect(tint('Execution mode')).not.toMatch(/bg-(success|primary|destructive|warning)\//);
  });

  it('draws every category a type carries, one the page does not know last, never lost', () => {
    renderSection([
      typeConfig('future_slot', 'Future Slot', { category: 'future_family' }),
      typeConfig('radio_writer', 'Radio Script Writer', { category: 'radio' }),
      typeConfig('router', 'Router'),
    ]);
    for (const name of ['Future Slot', 'Radio Script Writer', 'Router']) {
      expect(screen.getByText(name)).toBeTruthy();
    }
    // A rubric's heading says its name, then how many slots it holds.
    const headings = screen
      .getAllByRole('heading', { level: 4 })
      .map(heading => heading.textContent);
    expect(headings).toEqual([
      'settings.admin.llmConfig.categories.pipeline1',
      'settings.admin.llmConfig.categories.radio1',
      'settings.admin.llmConfig.categories.future_family1',
    ]);
    // Each rubric is a named region holding its own cards, and only them.
    const radio = screen.getByRole('region', {
      name: /settings\.admin\.llmConfig\.categories\.radio/,
    });
    expect(within(radio).getByText('Radio Script Writer')).toBeTruthy();
    expect(within(radio).queryByText('Router')).toBeNull();
  });

  it('files the slots of one rubric together, in the order the API lists them', () => {
    renderSection([
      typeConfig('jev_execution_mode', 'Automatic execution engine (Jev)', { category: 'jev' }),
      typeConfig('news_translation', 'News Translation', { category: 'inform' }),
      typeConfig('news_article', 'News Article', { category: 'inform' }),
      typeConfig('jev_parameter_kind', 'Guarded parameter values (Jev)', { category: 'jev' }),
    ]);
    const inform = screen.getByRole('region', {
      name: /settings\.admin\.llmConfig\.categories\.inform/,
    });
    const jev = screen.getByRole('region', { name: /settings\.admin\.llmConfig\.categories\.jev/ });
    expect(within(inform).getByText('News Translation')).toBeTruthy();
    expect(within(inform).getByText('News Article')).toBeTruthy();
    expect(within(jev).getByText('Automatic execution engine (Jev)')).toBeTruthy();
    expect(within(jev).getByText('Guarded parameter values (Jev)')).toBeTruthy();
    // What informs is drawn before the native decisions, whatever order the list came in.
    expect(inform.compareDocumentPosition(jev) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe('provider keys (owner, 2026-12-01)', () => {
  const KEYS: ProviderKeyStatus[] = [
    {
      provider: 'openai',
      display_name: 'OpenAI',
      has_db_key: true,
      masked_key: 'sk-…abcd',
      updated_at: '2026-12-01T10:00:00Z',
    },
    {
      provider: 'anthropic',
      display_name: 'Anthropic',
      has_db_key: false,
      masked_key: null,
      updated_at: null,
    },
  ];

  function renderWithKeys() {
    setLLMConfigMock([typeConfig('router', 'Router')], METADATA);
    llmConfigState.current = { ...llmConfigState.current, providers: KEYS };
    return render(<AdminLLMConfigSection lng="en" />);
  }

  it('folds the keys by default, saying how many are set', () => {
    renderWithKeys();
    const fold = screen.getByText('settings.admin.llmConfig.providers.title').closest('details');
    expect(fold).not.toBeNull();
    expect(fold).not.toHaveAttribute('open');
    // The count is the fold's own: read without opening it.
    expect(
      within(fold as HTMLElement).getByText('settings.admin.llmConfig.providers.count')
    ).toBeTruthy();
    // The slots are what the screen opens on.
    expect(screen.getByText('Router')).toBeVisible();
  });

  it('opens on a press and offers every provider its key', () => {
    renderWithKeys();
    const summary = screen.getByText('settings.admin.llmConfig.providers.title').closest('summary');
    fireEvent.click(summary as HTMLElement);
    const fold = (summary as HTMLElement).closest('details') as HTMLDetailsElement;
    fold.open = true;
    fireEvent(fold, new Event('toggle'));
    expect(within(fold).getByText('OpenAI')).toBeTruthy();
    expect(within(fold).getByText('sk-…abcd')).toBeTruthy();
    expect(within(fold).getByText('settings.admin.llmConfig.providers.notConfigured')).toBeTruthy();
    expect(
      within(fold).getAllByRole('button', { name: 'settings.admin.llmConfig.providers.edit' })
    ).toHaveLength(2);
  });
});

// --- max tokens above the model's output cap ------------------------------------
//
// Production 2026-10-18: a budget chosen for one model (200 000) survived a
// switch to a model the catalogue vouches caps at 128 000, and every call was
// refused. The request is now held to the cap; the screen says so where the
// value lives — on the card, and under the field while it is edited.

const CAPS_CAPPED: ModelCapabilities = {
  ...CAPS_FULL,
  model_id: 'capped-test',
  vouched_max_output_tokens: 128_000,
};

function renderWithCappedModel(configs: LLMTypeConfig[]) {
  setLLMConfigMock(configs, { ...METADATA, openai: [...METADATA.openai, CAPS_CAPPED] });
  return render(<AdminLLMConfigSection lng="en" />);
}

describe('max tokens above the model output cap', () => {
  it('flags the card whose budget its model cannot honour, and only that one', () => {
    renderWithCappedModel([
      typeConfig('subagent', 'Sub-agent', {
        effective: { model: 'capped-test', max_tokens: 200_000 },
        isOverridden: true,
      }),
      typeConfig('router', 'Router', { effective: { model: 'capped-test', max_tokens: 100_000 } }),
    ]);

    const flags = screen.getAllByText('settings.admin.llmConfig.types.maxTokensAboveCap');
    expect(flags).toHaveLength(1);
    expect(flags[0].closest('[role="button"]')?.textContent).toContain('Sub-agent');
  });

  it('flags nothing where nobody vouched for a cap, however large the budget', () => {
    // gpt-test publishes max_output_tokens 4096 — an uncurated column default.
    renderWithCappedModel([typeConfig('router', 'Router', { effective: { max_tokens: 200_000 } })]);

    expect(screen.queryByText('settings.admin.llmConfig.types.maxTokensAboveCap')).toBeNull();
  });

  it('warns under the field while the edited budget exceeds the cap', async () => {
    renderWithCappedModel([
      typeConfig('router', 'Router', { effective: { model: 'capped-test' } }),
    ]);
    const dialog = await openDialog('Router');
    const [maxTokens] = within(dialog).getAllByRole('spinbutton');
    const warningKey = 'settings.admin.llmConfig.config.maxTokensAboveCap';
    expect(within(dialog).queryByText(warningKey)).toBeNull();

    fireEvent.change(maxTokens, { target: { value: '200000' } });
    expect(maxTokens).toHaveAccessibleDescription(warningKey);

    fireEvent.change(maxTokens, { target: { value: '128000' } });
    expect(within(dialog).queryByText(warningKey)).toBeNull();
    expect(maxTokens).not.toHaveAccessibleDescription(warningKey);
  });

  it('warns the moment the model changes to one whose cap the kept budget exceeds', async () => {
    // The incident's own gesture: the model switched, the budget kept.
    const user = userEvent.setup();
    renderWithCappedModel([typeConfig('router', 'Router', { effective: { max_tokens: 200_000 } })]);
    const dialog = await openDialog('Router');
    const [maxTokens] = within(dialog).getAllByRole('spinbutton');
    const warningKey = 'settings.admin.llmConfig.config.maxTokensAboveCap';
    expect(maxTokens).not.toHaveAccessibleDescription(warningKey);

    const modelSelect = within(dialog)
      .getAllByRole('combobox')
      .find(combobox => combobox.textContent?.includes('gpt-test'));
    expect(modelSelect).toBeTruthy();
    await user.click(modelSelect as HTMLElement);
    await user.click(await screen.findByRole('option', { name: 'capped-test' }));

    expect(maxTokens).toHaveAccessibleDescription(warningKey);
  });

  it('warns about the slot default once the field is cleared, since the save applies it', async () => {
    renderWithCappedModel([
      typeConfig('router', 'Router', {
        effective: { model: 'capped-test' },
        defaults: { model: 'capped-test', max_tokens: 200_000 },
      }),
    ]);
    const dialog = await openDialog('Router');
    const [maxTokens] = within(dialog).getAllByRole('spinbutton');

    fireEvent.change(maxTokens, { target: { value: '' } });

    expect(maxTokens).toHaveAccessibleDescription(
      'settings.admin.llmConfig.config.maxTokensAboveCap'
    );
  });
});

// --- dialog: save diff semantics ----------------------------------------------

describe('dialog save (override diff)', () => {
  it('sends an EMPTY update when nothing was changed', async () => {
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('router', {});
  });

  it('sends ONLY the fields that differ from the defaults', async () => {
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    // max_tokens is the first number input (spinbutton) of the dialog.
    const [maxTokens] = screen.getAllByRole('spinbutton');
    fireEvent.change(maxTokens, { target: { value: '2222' } });
    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('router', { max_tokens: 2222 });
  });

  it('sends a changed slider param (temperature) as a float diff', async () => {
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    // Sliders order: temperature, top_p, frequency_penalty, presence_penalty.
    const [temperature] = screen.getAllByRole('slider');
    fireEvent.change(temperature, { target: { value: '1.3' } });
    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('router', { temperature: 1.3 });
  });

  it('does not resend a pre-existing override that matches the current form', async () => {
    // effective.temperature 1.5 differs from defaults 0.7 → the form starts at
    // 1.5 and save sends {temperature: 1.5} (unchanged fields stay omitted).
    renderSection([
      typeConfig('router', 'Router', {
        effective: { temperature: 1.5 },
        isOverridden: true,
      }),
    ]);
    await openDialog('Router');
    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('router', { temperature: 1.5 });
  });
});

// --- dialog: field visibility ---------------------------------------------------

describe('dialog sampling-param visibility', () => {
  it('native decisions expose only their deadline beside provider and model', async () => {
    renderSection([
      typeConfig('meeting_template_selection', 'Jev selection', {
        requiredKind: 'decision',
        effective: { provider: 'typesafe', model: 'jev-1.13.0', timeout_seconds: 2 },
      }),
    ]);
    const dialog = await openDialog('Jev selection');
    expect(within(dialog).queryAllByRole('slider')).toHaveLength(0);
    expect(within(dialog).getAllByRole('spinbutton')).toHaveLength(1);
    expect(within(dialog).queryByText('settings.admin.llmConfig.fields.maxTokens')).toBeNull();
    expect(within(dialog).getByText('settings.admin.llmConfig.fields.timeout')).toBeTruthy();
  });
  it('shows all four sliders for a fully-capable model', async () => {
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');
    expect(screen.getAllByRole('slider')).toHaveLength(4);
    expect(screen.getByText('settings.admin.llmConfig.fields.temperature')).toBeTruthy();
  });

  it('hides every sampling slider when the model supports none of them', async () => {
    renderSection([
      typeConfig('router', 'Router', {
        effective: { model: 'o-strict' },
        defaults: { model: 'o-strict' },
      }),
    ]);
    await openDialog('Router');
    expect(screen.queryAllByRole('slider')).toHaveLength(0);
    expect(screen.queryByText('settings.admin.llmConfig.fields.temperature')).toBeNull();
  });

  it('locks temperature/top_p and shows the constraint note when Anthropic thinking is active', async () => {
    renderSection([
      typeConfig('router', 'Router', {
        effective: {
          provider: 'anthropic',
          model: 'claude-test',
          reasoning_effort: { level: 'high', budget_tokens: null, exclude_from_output: false },
        },
        defaults: { provider: 'anthropic', model: 'claude-test' },
      }),
    ]);
    await openDialog('Router');
    // temperature + top_p hidden; frequency/presence still shown → 2 sliders.
    expect(screen.getAllByRole('slider')).toHaveLength(2);
    expect(screen.getByText('settings.admin.llmConfig.constraints.reasoningTemp')).toBeTruthy();
  });

  it('offers no separate global effort control any more (ADR-245)', async () => {
    // It produced the same Anthropic kwarg as reasoning_effort, and whichever
    // arrived last in the constructor kwargs won. One channel now.
    renderSection([
      typeConfig('router', 'Router', {
        effective: { provider: 'anthropic', model: 'claude-test' },
        defaults: { provider: 'anthropic', model: 'claude-test' },
      }),
      typeConfig('other', 'Other'),
    ]);
    await openDialog('Router');
    expect(screen.queryByText('settings.admin.llmConfig.fields.effort')).toBeNull();
    expect(screen.getByText('settings.admin.llmConfig.fields.reasoningEffort')).toBeTruthy();
  });

  it('marks a field with the overridden badge when it differs from the default', async () => {
    renderSection([
      typeConfig('router', 'Router', {
        effective: { temperature: 1.5 },
        isOverridden: true,
      }),
    ]);
    const dialog = await openDialog('Router');
    // The dialog renders in its own portal (excludes the card's badge): the
    // temperature field carries its own "overridden" badge.
    const badges = within(dialog as HTMLElement).queryAllByText(
      'settings.admin.llmConfig.types.overridden'
    );
    expect(badges.length).toBeGreaterThanOrEqual(1);
  });
});

// --- dialog: a model shows only the levels it runs -------------------------------

/** What the server publishes for `claude-sonnet-5-6`: thinking cannot be switched off. */
const CAPS_ALWAYS_ON: ModelCapabilities = {
  ...CAPS_FULL,
  model_id: 'claude-always-on',
  is_reasoning_model: true,
  reasoning_family: 'anthropic_adaptive_display',
  reasoning_levels: ['low', 'medium', 'high', 'xhigh', 'max'],
  reasoning_can_disable: false,
  reasoning_supports_exclude: true,
  reasoning_applied_levels: {
    provider_default: 'provider_default',
    none: 'low',
    minimal: 'low',
    low: 'low',
    medium: 'medium',
    high: 'high',
    xhigh: 'xhigh',
    max: 'max',
  },
};

/** `claude-sonnet-5-5` as published: the same ladder, with an off switch. */
const CAPS_CAN_STOP: ModelCapabilities = {
  ...CAPS_ANTHROPIC,
  model_id: 'claude-can-stop',
  reasoning_levels: ['none', 'low', 'medium', 'high', 'xhigh', 'max'],
  reasoning_applied_levels: {
    provider_default: 'provider_default',
    none: 'none',
    minimal: 'low',
    low: 'low',
    medium: 'medium',
    high: 'high',
    xhigh: 'xhigh',
    max: 'max',
  },
};

const NO_THINKING = { level: 'none', budget_tokens: null, exclude_from_output: false } as const;
const LOW_THINKING = { ...NO_THINKING, level: 'low' } as const;
const LEVEL_KEY = 'settings.admin.llmConfig.reasoningLevels';
const EFFORT_NAME = 'settings.admin.llmConfig.fields.reasoningEffort';

function renderWithBothClaudes(configs: LLMTypeConfig[]) {
  setLLMConfigMock(configs, { ...METADATA, anthropic: [CAPS_CAN_STOP, CAPS_ALWAYS_ON] });
  return render(<AdminLLMConfigSection lng="en" />);
}

/** A slot whose shipped default asks for no thinking, on a model that can stop. */
const SLOT_WITHOUT_THINKING = {
  provider: 'anthropic',
  model: 'claude-can-stop',
  reasoning_effort: NO_THINKING,
} as const;

describe('a model shows only the levels it runs (owner rule, 2026-12-22)', () => {
  it('moves a slot asking for no thinking to a model that cannot stop, and saves what it runs', async () => {
    // The incident's own gesture: the model changed, nothing else touched. The
    // save used to store no level, which the server reads as the slot's
    // default « none »: a level this model does not offer.
    const user = userEvent.setup();
    renderWithBothClaudes([
      typeConfig('briefing', 'Briefing', {
        effective: SLOT_WITHOUT_THINKING,
        defaults: SLOT_WITHOUT_THINKING,
      }),
    ]);
    const dialog = await openDialog('Briefing');
    const effort = () => within(dialog).getByRole('combobox', { name: EFFORT_NAME });
    expect(effort().textContent).toBe(`${LEVEL_KEY}.none`);

    const modelSelect = within(dialog)
      .getAllByRole('combobox')
      .find(combobox => combobox.textContent?.includes('claude-can-stop'));
    await user.click(modelSelect as HTMLElement);
    await user.click(await screen.findByRole('option', { name: 'claude-always-on' }));

    expect(effort().textContent).toBe(`${LEVEL_KEY}.low`);

    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('briefing', {
      model: 'claude-always-on',
      reasoning_effort: LOW_THINKING,
    });
  });

  it('lists the levels of the chosen model and no other choice', async () => {
    const user = userEvent.setup();
    renderWithBothClaudes([
      typeConfig('briefing', 'Briefing', {
        effective: { ...SLOT_WITHOUT_THINKING, model: 'claude-always-on' },
        defaults: SLOT_WITHOUT_THINKING,
        isOverridden: true,
      }),
    ]);
    const dialog = await openDialog('Briefing');

    await user.click(within(dialog).getByRole('combobox', { name: EFFORT_NAME }));

    const listed = (await screen.findAllByRole('option')).map(option => option.textContent);
    expect(listed).toEqual(CAPS_ALWAYS_ON.reasoning_levels.map(level => `${LEVEL_KEY}.${level}`));
  });

  it('opens a slot stored on such a model at the level it runs, and repairs it on save', async () => {
    // What production and development held on 2026-12-22: the model stored,
    // no level, « none » inherited. Opening the dialog showed an empty list.
    renderWithBothClaudes([
      typeConfig('briefing', 'Briefing', {
        effective: { ...SLOT_WITHOUT_THINKING, model: 'claude-always-on' },
        defaults: SLOT_WITHOUT_THINKING,
        isOverridden: true,
      }),
    ]);
    const dialog = await openDialog('Briefing');
    expect(within(dialog).getByRole('combobox', { name: EFFORT_NAME }).textContent).toBe(
      `${LEVEL_KEY}.low`
    );

    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('briefing', {
      model: 'claude-always-on',
      reasoning_effort: LOW_THINKING,
    });
  });

  it('says on the card the level the slot runs at, not the one it inherited', () => {
    renderWithBothClaudes([
      typeConfig('briefing', 'Briefing', {
        effective: { ...SLOT_WITHOUT_THINKING, model: 'claude-always-on' },
        defaults: SLOT_WITHOUT_THINKING,
        isOverridden: true,
      }),
      typeConfig('router', 'Router', {
        effective: SLOT_WITHOUT_THINKING,
        defaults: SLOT_WITHOUT_THINKING,
      }),
    ]);
    // The first card thinks at « low » whatever was asked; the second does not think.
    expect(screen.getByText('E:low')).toBeTruthy();
    expect(screen.queryByText('E:none')).toBeNull();
  });

  it('never loses what the slot asks: a model that can stop shows « none » again', async () => {
    const user = userEvent.setup();
    renderWithBothClaudes([
      typeConfig('briefing', 'Briefing', {
        effective: { ...SLOT_WITHOUT_THINKING, model: 'claude-always-on' },
        defaults: SLOT_WITHOUT_THINKING,
        isOverridden: true,
      }),
    ]);
    const dialog = await openDialog('Briefing');
    const effort = () => within(dialog).getByRole('combobox', { name: EFFORT_NAME });
    expect(effort().textContent).toBe(`${LEVEL_KEY}.low`);

    const modelSelect = within(dialog)
      .getAllByRole('combobox')
      .find(combobox => combobox.textContent?.includes('claude-always-on'));
    await user.click(modelSelect as HTMLElement);
    await user.click(await screen.findByRole('option', { name: 'claude-can-stop' }));

    // « low » was how the other model served « none »: nobody chose it, so it
    // does not travel. Back on the slot's own model the save stores nothing.
    expect(effort().textContent).toBe(`${LEVEL_KEY}.none`);
    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('briefing', {});
  });
});

// --- dialog: reset ---------------------------------------------------------------

describe('dialog reset', () => {
  it('refuses reset for non-overridden configs, focusable', async () => {
    // Refused through the dialog's pressed group (`aria-disabled`), still in the tab order. The
    // config it reads is the snapshot the dialog opened on: a reset never changes it under the
    // press, the dialog closes once the reset is done.
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');
    const reset = screen
      .getByText('settings.admin.llmConfig.config.resetButton')
      .closest('button')!;
    expect(reset).toHaveAttribute('aria-disabled', 'true');
    expect(reset.disabled).toBe(false);
    fireEvent.click(reset);
    expect(resetConfig).not.toHaveBeenCalled();
  });

  it('calls resetConfig for overridden configs', async () => {
    renderSection([
      typeConfig('router', 'Router', { effective: { temperature: 1.5 }, isOverridden: true }),
    ]);
    await openDialog('Router');
    fireEvent.click(screen.getByText('settings.admin.llmConfig.config.resetButton'));
    await waitFor(() => expect(resetConfig).toHaveBeenCalledWith('router'));
  });
});

// --- dialog: presses -------------------------------------------------------------

describe('dialog presses', () => {
  it('forgets a finished save: a change on its way afterwards spins neither button', async () => {
    const { rerender } = renderSection([
      typeConfig('router', 'Router', { effective: { temperature: 1.5 }, isOverridden: true }),
    ]);
    await openDialog('Router');
    // The hook's flag never rises for this save: the save's own end is what forgets its press.
    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());

    // Opened again while another change of the slot is on its way.
    await openDialog('Router');
    llmConfigState.current = { ...llmConfigState.current, updatingConfig: true };
    rerender(<AdminLLMConfigSection lng="en" />);

    const save = screen.getByText('common.save').closest('button')!;
    const reset = screen
      .getByText('settings.admin.llmConfig.config.resetButton')
      .closest('button')!;
    for (const button of [save, reset]) {
      expect(button).toHaveAttribute('aria-disabled', 'true');
      expect(button).not.toHaveAttribute('aria-busy');
    }
  });
});

// --- dialog: TTS provider config -----------------------------------------------

describe('TTS provider config block', () => {
  function ttsConfig(provider: string, model: string, providerConfig = '') {
    return typeConfig('voice_tts', 'Voice TTS', {
      effective: { provider, model, provider_config: providerConfig },
      defaults: { provider, model, provider_config: providerConfig },
      requiredKind: 'tts',
    });
  }

  it('renders the edge tuning block (rate/pitch/volume) with free-text voice inputs', async () => {
    renderSection([ttsConfig('edge', 'edge-tts')]);
    await openDialog('Voice TTS');
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.sectionTitle')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.rate')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.pitch')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.volume')).toBeTruthy();
    // voicesData is null in this harness → both pickers are free-text inputs.
    expect(
      screen.getAllByPlaceholderText('settings.admin.llmConfig.voiceTts.voiceIdPlaceholder')
    ).toHaveLength(2);
  });

  it('renders the elevenlabs tuning block (voice_settings sliders + speaker boost)', async () => {
    renderSection([ttsConfig('elevenlabs', 'eleven_v3')]);
    await openDialog('Voice TTS');
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.stability')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.similarityBoost')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.style')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.useSpeakerBoost')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.voiceTts.outputFormat')).toBeTruthy();
  });

  it('saves the TTS tuning as a stable-serialised provider_config diff', async () => {
    renderSection([ttsConfig('edge', 'edge-tts')]);
    await openDialog('Voice TTS');

    const [rate] = screen.getAllByPlaceholderText('+10%');
    fireEvent.change(rate, { target: { value: '+25%' } });
    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('voice_tts', {
      provider_config: '{"rate":"+25%"}',
    });
  });

  it('offers to narrow the voices to the administrator’s language where it narrows them', async () => {
    apiQueryState.current['/admin/voice/voices'] = {
      data: {
        provider: 'fishaudio',
        source: 'live',
        voices: [
          { voice_id: 'e'.repeat(32), label: 'Emma', gender: 'female', language: 'en' },
          { voice_id: 'f'.repeat(32), label: 'Emilie', gender: 'female', language: 'fr' },
          { voice_id: 'n'.repeat(32), label: 'Clone', gender: null, language: null },
        ],
      },
      loading: false,
    };
    renderSection([ttsConfig('fishaudio', 's2.1-pro')]);
    await openDialog('Voice TTS');

    expect(
      screen.getByRole('switch', { name: 'settings.voice_language_filter.only_language' })
    ).toBeChecked();
  });

  it('offers no language filter when every voice speaks every language', async () => {
    apiQueryState.current['/admin/voice/voices'] = {
      data: {
        provider: 'openai',
        source: 'static',
        voices: [
          { voice_id: 'alloy', label: 'Alloy', gender: null, language: null },
          { voice_id: 'nova', label: 'Nova', gender: 'female', language: null },
        ],
      },
      loading: false,
    };
    renderSection([ttsConfig('openai', 'tts-1')]);
    await openDialog('Voice TTS');

    expect(
      screen.queryByRole('switch', { name: 'settings.voice_language_filter.only_language' })
    ).toBeNull();
  });

  it('re-reads the Fish Audio catalogue after an unpin, which never reaches the save', async () => {
    const refetchVoices = vi.fn(async () => {});
    apiQueryState.current['/admin/voice/voices'] = {
      data: { provider: 'fishaudio', source: 'live', voices: [] },
      loading: false,
      refetch: refetchVoices,
    };
    apiQueryState.current['/admin/voice/fishaudio/library/pins'] = {
      data: { voice_ids: ['b'.repeat(32)], max_pins: 20 },
      loading: false,
      error: null,
      setData: vi.fn(),
    };
    apiClientMock.delete.mockResolvedValue({ voice_ids: [], max_pins: 20 });
    renderSection([ttsConfig('fishaudio', 's2.1-pro')]);
    await openDialog('Voice TTS');

    fireEvent.click(screen.getAllByRole('button', { name: /pinnedRemove/ })[0]);

    expect(apiClientMock.delete).toHaveBeenCalledWith(
      `/admin/voice/fishaudio/library/pins/${'b'.repeat(32)}`
    );
    await waitFor(() => expect(refetchVoices).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('voice_tts', {});
  });

  it('offers a configured Ollama server before anything discovered its speech models', async () => {
    // ADR-267 amendment 2026-12-04: no slot uses the server yet, so nothing listed
    // its models — the form had no way in.
    const user = userEvent.setup();
    setLLMConfigMock([ttsConfig('edge', 'edge-tts')], METADATA, { ollama: ['audio', 'tts'] });
    render(<AdminLLMConfigSection lng="en" />);
    const dialog = await openDialog('Voice TTS');

    const providerSelect = within(dialog)
      .getAllByRole('combobox')
      .find(combobox => combobox.textContent === 'edge');
    await user.click(providerSelect as HTMLElement);
    const offered = (await screen.findAllByRole('option')).map(option => option.textContent);
    // Its own engines of the kind, then the server — never a chat-only provider.
    expect(offered).toEqual(['edge', 'elevenlabs', 'ollama']);

    await user.click(screen.getByRole('option', { name: 'ollama' }));
    // The server is asked what it holds the moment it is chosen…
    expect(apiQueryCalls.current['/admin/llm-config/providers/ollama/models']?.enabled).toBe(true);
    // …and no voice is asked for while no model says whose voices are meant.
    expect(apiQueryCalls.current['/admin/voice/voices']?.enabled).toBe(false);
  });

  it('lists the voices of the chosen Ollama model, and says what a voice is', async () => {
    apiQueryState.current['/admin/voice/voices'] = {
      data: {
        provider: 'ollama',
        source: 'live',
        voices: [
          { voice_id: 'default', label: 'default', gender: null, language: null },
          { voice_id: 'Zoey', label: 'Zoey', gender: null, language: null },
        ],
      },
      loading: false,
    };
    // The server lists the slot's model as one that speaks.
    apiQueryState.current['/admin/llm-config/providers/ollama/models'] = {
      data: {
        models: [{ ...CAPS_TTS_EDGE, model_id: 'phonon' }],
        source: 'live',
        undescribed: [],
      },
      loading: false,
    };
    renderSection([ttsConfig('ollama', 'phonon', '{"voice_female":"Zoey"}')]);
    const dialog = await openDialog('Voice TTS');

    // A voice list is the MODEL's: the model travels with the request.
    expect(apiQueryCalls.current['/admin/voice/voices']).toEqual({
      params: { provider: 'ollama', model: 'phonon' },
      enabled: true,
    });
    expect(within(dialog).getByText('settings.admin.llmConfig.voiceTts.ollamaVoices')).toBeTruthy();
    // No control of another engine: the server refuses what it does not support.
    expect(within(dialog).queryByText('settings.admin.llmConfig.voiceTts.rate')).toBeNull();
    expect(within(dialog).queryByText('settings.admin.llmConfig.voiceTts.speed')).toBeNull();
  });

  it('does not send provider_config when the tuning matches the default blob', async () => {
    renderSection([ttsConfig('edge', 'edge-tts', '{"rate":"+10%"}')]);
    await openDialog('Voice TTS');
    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() => expect(updateConfig).toHaveBeenCalledTimes(1));
    expect(updateConfig).toHaveBeenCalledWith('voice_tts', {});
  });
});

describe('accessible names on dialog controls (audit F012)', () => {
  function ttsConfig(provider: string, model: string, providerConfig = '') {
    return typeConfig('voice_tts', 'Voice TTS', {
      effective: { provider, model, provider_config: providerConfig },
      defaults: { provider, model, provider_config: providerConfig },
      requiredKind: 'tts',
    });
  }

  it('names every list by its visible label: a combobox takes no name from its content', async () => {
    // Found in a real browser (axe `button-name`): provider, model, the two voices
    // and the audio formats were lists with no programmatic name at all.
    apiQueryState.current['/admin/voice/voices'] = {
      data: {
        provider: 'elevenlabs',
        source: 'live',
        voices: [{ voice_id: 'v1', label: 'Voice one', gender: null, language: null }],
      },
      loading: false,
    };
    renderSection([ttsConfig('elevenlabs', 'eleven_v3')]);
    const dialog = await openDialog('Voice TTS');

    for (const label of [
      'settings.admin.llmConfig.fields.provider',
      'settings.admin.llmConfig.fields.model',
      'settings.admin.llmConfig.voiceTts.voiceMale',
      'settings.admin.llmConfig.voiceTts.voiceFemale',
      'settings.admin.llmConfig.voiceTts.outputFormat',
    ]) {
      expect(within(dialog).getByRole('combobox', { name: label })).toBeTruthy();
    }
    // None is left for a screen reader to announce as « list » and nothing else.
    for (const list of within(dialog).getAllByRole('combobox')) {
      expect(list).toHaveAccessibleName();
    }
  });

  it('sampling sliders are named by their visible labels and operable', async () => {
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    // getByRole('slider', {name}) proves the programmatic association
    // (aria-labelledby -> the visible <Label>), not just label proximity.
    const temperature = screen.getByRole('slider', {
      name: 'settings.admin.llmConfig.fields.temperature',
    });
    expect(
      screen.getByRole('slider', { name: 'settings.admin.llmConfig.fields.topP' })
    ).toBeTruthy();

    // Nominal: the named control is the real input (value change flows).
    fireEvent.change(temperature, { target: { value: '0.9' } });
    expect((temperature as HTMLInputElement).value).toBe('0.9');

    // Focus: the named control is focusable.
    temperature.focus();
    expect(document.activeElement).toBe(temperature);
  });

  it('elevenlabs voice sliders and the speaker-boost checkbox are named and operable', async () => {
    renderSection([ttsConfig('elevenlabs', 'eleven_v3')]);
    await openDialog('Voice TTS');

    for (const key of ['stability', 'similarityBoost', 'style'] as const) {
      expect(
        screen.getByRole('slider', { name: `settings.admin.llmConfig.voiceTts.${key}` })
      ).toBeTruthy();
    }

    const boost = screen.getByRole('checkbox', {
      name: 'settings.admin.llmConfig.voiceTts.useSpeakerBoost',
    }) as HTMLInputElement;
    const before = boost.checked;
    fireEvent.click(boost);
    expect(boost.checked).toBe(!before);

    boost.focus();
    expect(document.activeElement).toBe(boost);
  });
});

// --- dialog save: structured 422 surfacing ------------------------------------
//
// Regression class (prod 2026-07-29): the backend rejects a thinking-enabled
// config whose effective max_tokens sits below the safety floor with an
// explicit structured 422 — but the old catch swallowed it behind a generic
// "save failed" toast, leaving the admin blind to the actual constraint.

describe('dialog save (structured 422 surfacing)', () => {
  it('localizes a model inherited from another provider', async () => {
    const { toast } = await import('sonner');
    updateConfig.mockRejectedValueOnce(
      Object.assign(new Error('422'), {
        data: {
          detail: {
            type: 'model_provider_mismatch',
            msg: 'raw English',
            ctx: { model: 'edge-tts', provider: 'edge' },
          },
        },
      })
    );
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');
    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'settings.admin.llmConfig.config.modelProviderMismatch'
      )
    );
    expect(screen.getByText('common.save')).toBeVisible();
  });
  it.each([
    ['fishaudio_voice_unavailable', 'lia_voice_unknown'],
    ['lia_voice_catalogue_unavailable', 'lia_voice_catalogue_unavailable'],
  ])('localizes the voice refusal %s and keeps the form open', async (type, wording) => {
    const { toast } = await import('sonner');
    updateConfig.mockRejectedValueOnce(
      Object.assign(new Error('refused'), { data: { detail: { type, msg: 'raw English' } } })
    );
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');
    fireEvent.click(screen.getByText('common.save'));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(`settings.voice_mode.lia_voices.errors.${wording}`)
    );
    expect(screen.getByText('common.save')).toBeVisible();
  });
  it('shows the localized explicit message for thinking_budget_below_floor', async () => {
    const { toast } = await import('sonner');
    updateConfig.mockRejectedValueOnce(
      Object.assign(new Error('422'), {
        data: {
          detail: {
            type: 'thinking_budget_below_floor',
            msg: 'raw backend msg',
            ctx: { floor: 4000, effective_max_tokens: 600 },
          },
        },
      })
    );
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'settings.admin.llmConfig.config.thinkingBudgetBelowFloor'
      )
    );
  });

  it('names the depth a model reasons at unasked (ADR-306)', async () => {
    // A Claude generation that thinks with no level set: "turn reasoning off"
    // is not advice the admin can follow, so the toast names the implicit
    // depth and the light level to pick instead.
    const { toast } = await import('sonner');
    updateConfig.mockRejectedValueOnce(
      Object.assign(new Error('422'), {
        data: {
          detail: {
            type: 'thinking_budget_below_floor',
            msg: 'raw backend msg',
            ctx: { floor: 4000, effective_max_tokens: 600, implicit_level: 'high' },
          },
        },
      })
    );
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'settings.admin.llmConfig.config.thinkingBudgetImplicitBelowFloor'
      )
    );
  });

  it('surfaces other structured msgs as the description of the generic toast', async () => {
    const { toast } = await import('sonner');
    updateConfig.mockRejectedValueOnce(
      Object.assign(new Error('422'), {
        data: {
          detail: { type: 'invalid_reasoning_effort', msg: 'explicit matrix message', ctx: {} },
        },
      })
    );
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.admin.llmConfig.config.error', {
        description: 'explicit matrix message',
      })
    );
  });

  it('keeps the generic toast for unstructured failures', async () => {
    const { toast } = await import('sonner');
    updateConfig.mockRejectedValueOnce(new Error('network down'));
    renderSection([typeConfig('router', 'Router')]);
    await openDialog('Router');

    fireEvent.click(screen.getByText('common.save'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('settings.admin.llmConfig.config.error')
    );
  });
});

// --- discovered Ollama models (ADR-267) ----------------------------------------
// The live listing publishes what the Ollama server declared about each tag:
// a thinking model carries the full ladder, a plain one `none` alone, and the
// two OpenAI penalties the native client cannot express are not offered.

const OLLAMA_MODELS_URL = '/admin/llm-config/providers/ollama/models';

const OLLAMA_THINKING: ModelCapabilities = {
  ...CAPS_FULL,
  model_id: 'qwen3.8:27b',
  is_reasoning_model: true,
  reasoning_family: 'ollama',
  reasoning_levels: ['none', 'low', 'medium', 'high', 'max'],
  supports_frequency_penalty: false,
  supports_presence_penalty: false,
  cost_input: 0,
  cost_output: 0,
};

const OLLAMA_PLAIN: ModelCapabilities = {
  ...OLLAMA_THINKING,
  model_id: 'gemma4:26b',
  is_reasoning_model: false,
  reasoning_levels: ['none'],
};

function publishOllamaModels(models: ModelCapabilities[]) {
  apiQueryState.current[OLLAMA_MODELS_URL] = {
    data: { models: models.map(m => ({ ...m, size: '27B', family: 'test' })), source: 'live' },
    loading: false,
  };
}

function ollamaConfig(model: string) {
  return typeConfig('response', 'Response', {
    effective: { provider: 'ollama', model },
    defaults: { provider: 'ollama', model },
  });
}

describe('discovered Ollama models (ADR-267)', () => {
  it('offers the reasoning widget with the server-declared ladder on a thinking model', async () => {
    publishOllamaModels([OLLAMA_THINKING, OLLAMA_PLAIN]);
    renderSection([ollamaConfig('qwen3.8:27b')]);
    await openDialog('Response');
    expect(screen.getByText('settings.admin.llmConfig.fields.reasoningEffort')).toBeTruthy();
    expect(screen.getByText('settings.admin.llmConfig.ollama.live')).toBeTruthy();
  });

  it('hides the two penalties the native client cannot express, keeps temperature and top_p', async () => {
    publishOllamaModels([OLLAMA_THINKING, OLLAMA_PLAIN]);
    renderSection([ollamaConfig('qwen3.8:27b')]);
    await openDialog('Response');
    expect(screen.getAllByRole('slider')).toHaveLength(2);
    expect(screen.getByText('settings.admin.llmConfig.fields.temperature')).toBeTruthy();
    expect(screen.queryByText('settings.admin.llmConfig.fields.frequencyPenalty')).toBeNull();
    expect(screen.queryByText('settings.admin.llmConfig.fields.presencePenalty')).toBeNull();
  });

  it('still shows the switch-off alone on a model that cannot think', async () => {
    publishOllamaModels([OLLAMA_THINKING, OLLAMA_PLAIN]);
    renderSection([ollamaConfig('gemma4:26b')]);
    await openDialog('Response');
    // `none` is on the ladder, so the widget is offered — with that single depth.
    expect(screen.getByText('settings.admin.llmConfig.fields.reasoningEffort')).toBeTruthy();
  });

  it('offers no reasoning widget at all when the server is unreachable (no declaration)', async () => {
    apiQueryState.current[OLLAMA_MODELS_URL] = {
      data: { models: [], source: 'fallback' },
      loading: false,
    };
    renderSection([ollamaConfig('qwen3.8:27b')]);
    await openDialog('Response');
    expect(screen.queryByText('settings.admin.llmConfig.fields.reasoningEffort')).toBeNull();
    expect(screen.getByText('settings.admin.llmConfig.ollama.fallback')).toBeTruthy();
  });
});
