/**
 * The instance's own Ollama server as a voice (owner request 2026-12-04, ADR-267 amendment).
 *
 * An administrator gives a voice slot to the server before anything discovered its models:
 * the provider is offered because the server is CONFIGURED, the model list is what the server
 * holds of that kind, and the voices are those of the model chosen — asked for that model, and
 * never for a name the server did not list. The voice settings then say the truth of a
 * transcription engine the instance runs itself: nothing is billed, and it is no cloud.
 *
 * Hermetic: every API boundary is mocked, no server and no speech model is contacted.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream, waitForHydration } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { surfaceRoutes } from '../fixtures/settings-surfaces';
import fr from '../../locales/fr/translation.json';
import type { LLMAgentConfig, LLMTypeConfig, ModelCapabilities } from '../../src/types/llm-config';

const VOICE_TTS = fr.settings.admin.llmConfig.voiceTts;
const VOICE_MODE = fr.settings.voice_mode;
/** A sentence of the voice settings, naming the engine as the screen does. */
const ofOllama = (sentence: string): string => sentence.replace('{{provider}}', 'Ollama');

function model(modelId: string, kind: ModelCapabilities['kind']): ModelCapabilities {
  return {
    model_id: modelId,
    kind,
    max_output_tokens: 4096,
    vouched_max_output_tokens: null,
    supports_tools: false,
    supports_structured_output: false,
    supports_vision: false,
    is_reasoning_model: false,
    reasoning_family: 'none',
    reasoning_levels: [],
    reasoning_can_disable: true,
    reasoning_supports_budget: false,
    reasoning_supports_exclude: false,
    reasoning_budget_range: null,
    reasoning_doc_i18n_key: null,
    supports_temperature: false,
    supports_top_p: false,
    supports_frequency_penalty: false,
    supports_presence_penalty: false,
    cost_input: null,
    cost_output: null,
  };
}

const EDGE: LLMAgentConfig = {
  provider: 'edge',
  provider_config: '{"voice_female":"fr-FR-DeniseNeural","voice_male":"fr-FR-HenriNeural"}',
  model: 'edge-tts',
  temperature: 0.7,
  top_p: 1,
  frequency_penalty: 0,
  presence_penalty: 0,
  max_tokens: 1000,
  timeout_seconds: null,
  reasoning_effort: null,
  context_window: null,
};

const VOICE_SLOT: LLMTypeConfig = {
  llm_type: 'voice_tts',
  info: {
    llm_type: 'voice_tts',
    display_name: 'Voice TTS',
    category: 'voice',
    description_key: '',
    required_capabilities: [],
    power_tier: null,
    required_kind: 'tts',
  },
  effective: EDGE,
  overrides: {},
  defaults: EDGE,
  is_overridden: false,
};

const EDGE_VOICES = [
  { voice_id: 'fr-FR-DeniseNeural', label: 'Denise', gender: 'female', language: 'fr' },
  { voice_id: 'fr-FR-HenriNeural', label: 'Henri', gender: 'male', language: 'fr' },
];
/** What the server lists for the speech model: its own voice first, then its names. */
const MODEL_VOICES = ['default', 'Zoey', 'Easton'].map(name => ({
  voice_id: name,
  label: name,
  gender: null,
  language: null,
}));

for (const width of [390, 1280]) {
  test(`an administrator gives a voice slot to the instance's Ollama server @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'fr', is_superuser: true });
    const voiceRequests: string[] = [];
    const saved: unknown[] = [];
    await mockApi([
      idleNotificationStream,
      { url: '**/api/v1/admin/llm-config/types', json: { configs: [VOICE_SLOT] } },
      { url: '**/api/v1/admin/llm-config/providers', json: { providers: [] } },
      {
        // Nothing discovered the server yet: it lists no model, and is offered all the same.
        url: '**/api/v1/admin/llm-config/metadata/models?*',
        json: {
          providers: { edge: [model('edge-tts', 'tts')], openai: [model('gpt-chat', 'chat')] },
          live_catalogues: { ollama: ['audio', 'chat', 'tts'] },
        },
      },
      {
        // The server's own listing: one model that speaks, one that only chats.
        url: '**/api/v1/admin/llm-config/providers/ollama/models',
        json: {
          models: [model('phonon', 'tts'), model('qwen-local', 'chat')],
          source: 'live',
          undescribed: [],
        },
      },
      {
        url: '**/api/v1/admin/voice/voices**',
        handler: async route => {
          const url = new URL(route.request().url());
          voiceRequests.push(url.search);
          const ollama = url.searchParams.get('provider') === 'ollama';
          await route.fulfill({
            json: ollama
              ? { provider: 'ollama', source: 'live', voices: MODEL_VOICES }
              : { provider: 'edge', source: 'static', voices: EDGE_VOICES },
          });
        },
      },
      {
        url: '**/api/v1/admin/llm-config/types/voice_tts',
        method: 'PUT',
        handler: async route => {
          saved.push(route.request().postDataJSON());
          await route.fulfill({ json: VOICE_SLOT });
        },
      },
    ]);
    await page.goto('/fr/dashboard/settings?section=admin-llm-config');
    await waitForHydration(page, 'main');
    await page.locator('main').getByText('Voice TTS', { exact: true }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();

    // Every list answers to its visible label (a combobox takes no name from its content).
    const fields = fr.settings.admin.llmConfig.fields;
    // The server is offered to a voice slot although no listing names one of its models.
    const provider = dialog.getByRole('combobox', { name: fields.provider, exact: true });
    await expect(provider).toHaveText('edge');
    await provider.click();
    await expect(page.getByRole('option')).toHaveText(['edge', 'ollama']);
    await page.getByRole('option', { name: 'ollama', exact: true }).click();

    // Its speech model alone is offered: a chat model cannot read aloud.
    const modelField = dialog.getByRole('combobox', { name: fields.model, exact: true });
    await modelField.click();
    await expect(page.getByRole('option')).toHaveText(['phonon']);
    // No voice was asked of the server while no model said whose voices are meant.
    expect(voiceRequests.filter(search => search.includes('ollama'))).toEqual([]);
    await page.getByRole('option', { name: 'phonon', exact: true }).click();

    // The voices are the MODEL's: the request names it, and the pickers offer its names.
    const maleVoice = dialog.getByRole('combobox', { name: VOICE_TTS.voiceMale, exact: true });
    await expect(maleVoice).toBeVisible();
    expect(voiceRequests.filter(search => search.includes('ollama'))).toEqual([
      '?provider=ollama&model=phonon',
    ]);
    // A voice of the former engine is none of this model's: no choice is shown as made.
    await expect(maleVoice).toHaveText(VOICE_TTS.pickVoice);
    await maleVoice.click();
    await expect(page.getByRole('option')).toHaveText(['default', 'Zoey', 'Easton']);
    await page.getByRole('option', { name: 'Zoey', exact: true }).click();
    // What a voice is, said under the pickers — and no control of another engine.
    await expect(dialog.getByText(VOICE_TTS.ollamaVoices, { exact: true })).toBeVisible();
    await expect(dialog.getByText(VOICE_TTS.rate, { exact: true })).toHaveCount(0);

    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true
    );
    expect(
      (await new AxeBuilder({ page }).include('[role="dialog"]').analyze()).violations
    ).toEqual([]);
    await keepShot(page, `ollama-voice-slot-${width}.png`);

    await dialog.getByRole('button', { name: fr.common.save, exact: true }).click();
    await expect.poll(() => saved.length).toBe(1);
    const update = saved[0] as { provider?: string; model?: string; provider_config?: string };
    expect(update.provider).toBe('ollama');
    expect(update.model).toBe('phonon');
    expect(JSON.parse(update.provider_config ?? '{}')).toMatchObject({ voice_male: 'Zoey' });
  });
}

test('the voice settings never call billed, or a cloud, an engine the instance runs', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await authenticate({ language: 'fr', voice_mode_enabled: true, voice_stt_mode: 'remote' });
  const preference = '**/api/v1/auth/me/voice-mode-preference';
  await mockApi([
    ...surfaceRoutes.filter(route => route.url !== preference),
    {
      url: preference,
      json: {
        voice_mode_enabled: true,
        voice_stt_mode: 'remote',
        stt_remote_available: true,
        stt_remote_provider: 'ollama',
        stt_remote_billed: false,
      },
    },
    idleNotificationStream,
  ]);
  await page.goto('/fr/dashboard/settings?section=voice-mode');
  await waitForHydration(page, '#settings-section-voice-mode');
  const section = page.locator('#settings-section-voice-mode');

  await expect(
    section.getByRole('button', { name: ofOllama(VOICE_MODE.stt_mode_remote_named) })
  ).toBeVisible();
  await expect(
    section.getByText(ofOllama(VOICE_MODE.stt_mode_remote_description_own_server), { exact: true })
  ).toBeVisible();
  await expect(
    section.getByText(ofOllama(VOICE_MODE.stt_remote_privacy_notice_own_server), { exact: true })
  ).toBeVisible();
  // A vendor's sentences are not drawn beside them: nothing says billed, nor cloud.
  await expect(
    section.getByText(ofOllama(VOICE_MODE.stt_mode_remote_description), { exact: true })
  ).toHaveCount(0);
  await expect(
    section.getByText(ofOllama(VOICE_MODE.stt_remote_privacy_notice), { exact: true })
  ).toHaveCount(0);

  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await keepShot(page, 'voice-mode-own-server-390.png');
});
