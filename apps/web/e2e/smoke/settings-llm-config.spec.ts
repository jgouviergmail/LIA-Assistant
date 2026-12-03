/**
 * The LLM configuration as an administrator reads it (owner, 2026-12-02): the provider keys
 * fold away, and the slots stand under rubrics that say what they serve — the JEV slots
 * together, the slots of one feature side by side — in the order the server gives them.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import type {
  LLMAgentConfig,
  LLMTypeConfig,
  ModelCapabilities,
  ProviderKeyStatus,
} from '../../src/types/llm-config';

const MODEL: ModelCapabilities = {
  model_id: 'model-a',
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
const AGENT: LLMAgentConfig = {
  provider: 'provider_a',
  provider_config: '',
  model: MODEL.model_id,
  temperature: 0.7,
  top_p: 1,
  frequency_penalty: 0,
  presence_penalty: 0,
  max_tokens: 1000,
  timeout_seconds: null,
  reasoning_effort: null,
  context_window: null,
};

/** [slot, name as the screen shows it, rubric], in the order the server lists the slots. */
const SLOTS = [
  ['router', 'Router', 'pipeline'],
  ['planner', 'Planner', 'pipeline'],
  ['response', 'Response', 'query_response'],
  ['memory_extraction', 'Memory extraction', 'memory'],
  ['news_translation', 'News — translation', 'inform'],
  ['news_article', 'News — article', 'inform'],
  ['news_curator', 'News — feed', 'inform'],
  ['media_curator', 'Media — curator', 'inform'],
  ['meeting_minutes', 'Meeting minutes', 'document'],
  ['language_partner', 'Language partner', 'training'],
  ['jev_meeting_template', 'Meeting template choice', 'jev'],
  ['jev_radio_verification', 'Radio line verification', 'jev'],
] as const;

const configs: LLMTypeConfig[] = SLOTS.map(([llmType, displayName, category]) => ({
  llm_type: llmType,
  info: {
    llm_type: llmType,
    display_name: displayName,
    category,
    description_key: '',
    required_capabilities: [],
    power_tier: null,
    required_kind: 'chat',
  },
  effective: AGENT,
  overrides: {},
  defaults: AGENT,
  is_overridden: false,
}));

const key = (provider: string, name: string, configured: boolean): ProviderKeyStatus => ({
  provider,
  display_name: name,
  has_db_key: configured,
  masked_key: configured ? 'sk-…4f2a' : null,
  updated_at: configured ? '2026-11-30T10:00:00Z' : null,
});
const providers = [
  key('provider_a', 'Provider A', true),
  key('provider_b', 'Provider B', true),
  key('provider_c', 'Provider C', false),
];

for (const width of [390, 1280]) {
  test(`the LLM configuration folds the keys and sorts the slots by what they serve @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr', is_superuser: true });
    await mockApi([
      idleNotificationStream,
      { url: '**/api/v1/admin/llm-config/types', json: { configs } },
      { url: '**/api/v1/admin/llm-config/providers', json: { providers } },
      {
        url: '**/api/v1/admin/llm-config/metadata/models?*',
        json: { providers: { provider_a: [MODEL] } },
      },
      { url: '**/api/v1/admin/llm-config/providers/ollama/models', json: { models: [] } },
      { url: '**/api/v1/admin/voice/voices**', json: { voices: [] } },
    ]);
    await page.goto('/fr/dashboard/settings?section=admin-llm-config');
    const main = page.locator('main');
    await expect(main.getByText('Router', { exact: true })).toBeVisible();

    // The provider keys are one folded panel that says how many are set.
    // (A native disclosure: its state is the element's own `open`.)
    const keys = main
      .locator('details')
      .filter({ has: page.getByText('Clés API des providers', { exact: true }) });
    const toggle = keys.locator('summary');
    await expect(keys).toHaveJSProperty('open', false);
    await expect(toggle).toContainText('2 sur 3 configurées');
    // Mounted, and out of sight: a key being typed survives a fold.
    const unset = main.getByText(/^Provider C/);
    await expect(unset).toHaveCount(1);
    await expect(unset).toBeHidden();
    await toggle.focus();
    await page.keyboard.press('Enter');
    await expect(keys).toHaveJSProperty('open', true);
    await expect(unset).toBeVisible();
    await page.keyboard.press('Enter');
    await expect(keys).toHaveJSProperty('open', false);
    await expect(toggle).toBeFocused();

    // The rubrics, in the server's order: only those that hold a slot are drawn.
    const rubrics = main.getByRole('heading', { level: 4 });
    await expect(rubrics).toHaveText([
      /^Pipeline/,
      /^Requête & Réponse/,
      /^Mémoire et journaux/,
      /^S’informer \(News, Média\)/,
      /^Documenter/,
      /^S’entraîner/,
      /^JEV/,
    ]);
    // A rubric is a named group: the slots of one feature stand together under it.
    const inform = main.getByRole('region', { name: /^S’informer/ });
    await expect(inform.getByText(/^(News|Media) — /)).toHaveText([
      'News — translation',
      'News — article',
      'News — feed',
      'Media — curator',
    ]);
    const jev = main.getByRole('region', { name: /^JEV/ });
    await expect(jev.getByText('Meeting template choice', { exact: true })).toBeVisible();
    await expect(jev.getByText('Radio line verification', { exact: true })).toBeVisible();
    // Every rubric title carries its icon, in the theme's colour, and its count.
    for (const heading of await rubrics.all()) {
      await expect(heading.locator('svg').first()).toBeVisible();
    }
    await expect(rubrics.nth(3)).toContainText('4');

    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true
    );
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `llm-config-${width}.png`, { fullPage: true });
  });
}
