/**
 * Chat journey — the live mode (ADR-299), hermetic.
 *
 * The provider is played by `page.routeWebSocket`: it acknowledges the setup,
 * emits the person's transcript, asks `send_to_lia`, and receives the tool
 * response — in BINARY frames, as the real provider sends them (measured on
 * Docker dev 2026-09-18: a text-frame fake let a text-only reader pass while
 * the real session stayed on « Connecting… » for ever). The API is mocked
 * (connector, config, start, turns, end, chat stream); the microphone is
 * Chromium's fake device. Proves in a real browser tree that:
 *  - the Live button appears with the capability and an active connector;
 *  - the banner is a named region with its controls reachable;
 *  - a delegated request lands in the thread as a user bubble and its answer
 *    streams, stamped with the session;
 *  - the tool response carries the flattened answer back to the voice;
 *  - End posts the outcome and the closing card names LIA's cost.
 *
 * A second journey plays a DIRECT session (ADR-300 wave 4): the third entry
 * of the voice menu, the start posted with its mode, a function call the
 * provider makes answered through the API's tool door and nothing in the
 * thread, the banner naming the session and the lookup.
 *
 * A third plays the standby (ADR-329): the banner's door puts the session to
 * sleep — the provider's socket closed, the API told, the banner saying what
 * wakes it — and « Wake up » opens a NEW provider connection on the wake's
 * credential; the closing card counts the sleep.
 *
 * A fourth plays the camera (ADR-299 amendment 2026-12-04) on Chromium's fake
 * device: offered where the start published its policy, turned on by the
 * person, its JPEG images sent with the detail asked, its preview and witness
 * shown — and the camera itself released (its track ended) when the session
 * sleeps.
 *
 * No backend, LLM, or paid provider is contacted.
 */
import { test, expect, waitForMockGate, type MockRoute } from '../fixtures';
import { ANNEX_DISCUSSION_ID, discussionFixture } from '../fixtures/discussions';
import { liveSessionDeadlines } from '../fixtures/live';
import { avatarRoutes, installSimliPeer, spokenWave } from '../fixtures/simli';
import { keepShot } from '../fixtures/evidence';
import { scanPage } from '../a11y/scan';
import { expectNoOverflow } from './overflow-report';
import { suiteNow } from '../fixtures/clock';

declare global {
  interface Window {
    /** The video tracks the page's camera handed out, recorded for the camera journey. */
    __liaCameraTracks?: MediaStreamTrack[];
  }
}

test.use({
  launchOptions: {
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
  },
});

// The fake microphone is a Chromium launch flag: WebKit refuses to start with it,
// and Playwright grants Firefox no microphone permission (both measured in the
// browser matrix).
test.skip(({ browserName }) => browserName !== 'chromium', 'the fake microphone is Chromium-only');

const SESSION = 'a'.repeat(32);
const CONVERSATION_ID = '00000000-0000-4000-8000-00000000c001';

const APP_CONFIG = {
  sse: { heartbeat_interval_seconds: 15 },
  rate_limits: { enabled: false, per_minute: 60, burst: 10 },
  i18n: { supported_languages: ['fr', 'en'], default_language: 'fr' },
  features: {
    tool_approval_enabled: true,
    attachments_enabled: false,
    rag_spaces_enabled: false,
    rag_spaces_embedding_model: '',
    live_enabled: true,
  },
  api_version: 'v1',
};

const START = {
  session_id: SESSION,
  conversation_id: CONVERSATION_ID,
  conversation_revision: 0,
  provider: 'gemini',
  model: 'gemini-x-live',
  mode: 'delegated',
  run_id: `live_session_${SESSION}`,
  credential: 'tok',
  connection: 'token',
  session_max_minutes: 30,
  idle_timeout_seconds: 300,
  standby_max_seconds: 28_800,
  setup: { model: 'models/gemini-x-live' },
  preferences: {
    interruptions: true,
    end_of_speech: 'normal',
    result_delivery: 'interrupt',
  },
  capabilities: {
    async_delegation: true,
    delivery_scheduling: true,
    reports_idle: false,
    cancels_on_interruption: true,
    configurable_vad: true,
    resumes: true,
    thinking: false,
    direct_tools: true,
    portal_voice: false,
  },
  delegation_tool_name: 'send_to_lia',
  delegation_timeout_seconds: 90,
  delegation_result_max_tokens: 600,
  turn_text_max_chars: 4000,
  rates: {
    pricing_unit: 'per_1m_tokens',
    input_unit_price: 0.75,
    output_unit_price: 4.5,
    audio_input_unit_price: 3,
    audio_output_unit_price: 12,
    usd_eur_rate: 0.9,
  },
  session_budget_eur: null,
};

const LIVE_CONFIG = {
  session_max_minutes: 30,
  connect_window_seconds: 60,
  idle_timeout_seconds: 300,
  hidden_grace_seconds: 20,
  standby_max_seconds: 28_800,
  delegation_timeout_seconds: 90,
  delegation_result_max_tokens: 600,
  delegation_tool_name: 'send_to_lia',
  turn_text_max_chars: 4000,
  delegation_lines: { timed_out: 'T', result_cut: 'C', superseded: 'X', empty_request: 'E' },
  direct_lines: { lookup_failed: 'F' },
  session_max_bounds: { min: 1, max: 240 },
  idle_timeout_bounds: { min: 5, max: 3600 },
  unlimited_value: 0,
  tone_lines: { warm: 'LIA said this warmly.' },
};

function sseAnswer(text: string): string {
  // The answering model declared its register (ADR-253): the voice is handed its note.
  const done = {
    type: 'done',
    content: '',
    metadata: { expressivity: { register: 'warm', intensity: 0.6, accent: 'none' } },
  };
  return (
    `data: ${JSON.stringify({ type: 'token', content: text, metadata: null })}\n\n` +
    `data: ${JSON.stringify(done)}\n\n`
  );
}

function routes(
  chatBodies: Array<Record<string, unknown>>,
  endBodies: unknown[],
  startBodies: unknown[] = [],
  toolBodies: unknown[] = [],
  turnBodies: unknown[] = [],
  endRelay: string | null = null,
  standbyBodies: Array<{ url: string; body: unknown }> = [],
  endFigures: Record<string, unknown> = {}
): MockRoute[] {
  return [
    { url: '**/api/v1/config', json: APP_CONFIG },
    {
      url: '**/api/v1/live/connectors',
      json: {
        connectors: [
          {
            provider: 'gemini',
            connector_type: 'gemini_live',
            status: 'active',
            settings: {
              model: 'gemini-x-live',
              voice: 'Kore',
              thinking_level: null,
              idle_timeout_seconds: 300,
              session_max_minutes: 30,
            },
            model_settings: {},
            functionally_verified: true,
            capabilities: START.capabilities,
            active: true,
          },
        ],
        active_provider: 'gemini',
      },
    },
    { url: '**/api/v1/live/config', json: LIVE_CONFIG },
    {
      url: '**/api/v1/live/sessions',
      method: 'POST',
      handler: async route => {
        const body = (route.request().postDataJSON() ?? {}) as {
          mode?: string;
          conversation_id?: string;
          conversation_revision?: number;
        };
        startBodies.push(body);
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            ...START,
            ...liveSessionDeadlines(START.session_max_minutes, LIVE_CONFIG.connect_window_seconds),
            mode: body.mode ?? 'delegated',
            conversation_id: body.conversation_id ?? START.conversation_id,
            conversation_revision: body.conversation_revision ?? START.conversation_revision,
          }),
        });
      },
    },
    {
      url: `**/api/v1/live/sessions/${SESSION}/tools`,
      method: 'POST',
      handler: async route => {
        toolBodies.push(route.request().postDataJSON());
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            text: 'Deux rendez-vous demain : le dentiste à neuf heures.',
            ok: true,
          }),
        });
      },
    },
    {
      url: `**/api/v1/live/sessions/${SESSION}/turns`,
      method: 'POST',
      handler: async route => {
        turnBodies.push(route.request().postDataJSON());
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ user_message_id: null, assistant_message_id: null }),
        });
      },
    },
    {
      url: `**/api/v1/live/sessions/${SESSION}/standby`,
      method: 'POST',
      handler: async route => {
        standbyBodies.push({ url: 'standby', body: route.request().postDataJSON() });
        const now = suiteNow();
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            standby_since: new Date(now).toISOString(),
            awake_seconds: 4,
            standby_deadline_at: new Date(now + 28_800_000).toISOString(),
            relay: null,
          }),
        });
      },
    },
    {
      url: `**/api/v1/live/sessions/${SESSION}/wake`,
      method: 'POST',
      handler: async route => {
        standbyBodies.push({ url: 'wake', body: route.request().postDataJSON() });
        const deadlines = liveSessionDeadlines(
          START.session_max_minutes,
          LIVE_CONFIG.connect_window_seconds
        );
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            credential: {
              credential: 'tok-wake',
              credential_expires_at: deadlines.credential_expires_at,
              connect_deadline_at: deadlines.connect_deadline_at,
              connection: 'token',
              setup: { model: 'models/gemini-x-live', rendered: 'at-wake' },
            },
            expires_at: deadlines.expires_at,
            extensions: 0,
          }),
        });
      },
    },
    {
      url: `**/api/v1/live/sessions/${SESSION}/end`,
      method: 'POST',
      handler: async route => {
        endBodies.push(route.request().postDataJSON());
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            summary_message_id: 'sum1',
            duration_seconds: 65,
            delegations: 1,
            voice_turns: 0,
            extensions: 0,
            usage: {
              tokens_in: 10,
              tokens_out: 5,
              tokens_cache: 0,
              cost_eur: 0.0012,
              google_api_requests: 0,
            },
            relay: endRelay,
            standbys: 0,
            standby_seconds: 0,
            ...endFigures,
          }),
        });
      },
    },
    {
      url: '**/api/v1/conversations/me',
      json: {
        id: CONVERSATION_ID,
        user_id: '00000000-0000-4000-8000-000000000001',
        title: 'Live',
        message_count: 0,
        total_tokens: 0,
        created_at: '2026-09-18T09:00:00Z',
        updated_at: '2026-09-18T09:00:00Z',
      },
    },
    {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: [],
        conversation_id: CONVERSATION_ID,
        total_count: 0,
        has_more: false,
        next_cursor: null,
      },
    },
    { url: '**/api/v1/conversations/me/totals', json: {} },
    { url: '**/api/v1/agents/health', json: { status: 'healthy', graph_compiled: true } },
    { url: '**/api/v1/agents/runs/active', json: { active: false } },
    { url: '**/api/v1/agents/hitl/pending', json: null },
    { url: '**/api/v1/usage/**', json: {} },
    {
      url: '**/api/v1/agents/chat/stream',
      method: 'POST',
      handler: async route => {
        chatBodies.push((route.request().postDataJSON() ?? {}) as Record<string, unknown>);
        await route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          body: sseAnswer('Deux réunions demain.'),
        });
      },
    },
  ];
}

for (const mode of ['delegated', 'direct'] as const) {
  test(`Simli owns ${mode} PCM, persists during silence and closes on standby`, async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await context.grantPermissions(['microphone']);
    const frames = await installSimliPeer(page);
    const starts: unknown[] = [];
    const releases: unknown[] = [];
    const standbyBodies: Array<{ url: string; body: unknown }> = [];
    const user = await authenticate({ voice_enabled: true, speaking_avatar_enabled: true });
    await mockApi([
      ...routes([], [], [], [], [], null, standbyBodies),
      ...avatarRoutes(starts, releases),
      {
        url: '**/api/v1/auth/me/voice-preference',
        method: 'PATCH',
        handler: async route => {
          user.voice_enabled = false;
          await route.fulfill({ json: { voice_enabled: false } });
        },
      },
    ]);
    await page.route('**/models/wake/**', route => route.fulfill({ status: 404, body: '' }));
    let speak: () => void = () => {
      throw new Error('provider_not_connected');
    };
    let setups = 0;
    await page.routeWebSocket(/generativelanguage\.googleapis\.com/, ws => {
      const frame = (payload: unknown) => ws.send(Buffer.from(JSON.stringify(payload)));
      speak = () =>
        frame({
          serverContent: {
            modelTurn: {
              parts: [
                {
                  inlineData: {
                    mimeType: 'audio/pcm;rate=24000',
                    data: Buffer.from(spokenWave(), 'base64').subarray(44).toString('base64'),
                  },
                },
              ],
            },
            generationComplete: true,
            turnComplete: true,
          },
        });
      ws.onMessage(message => {
        if ((JSON.parse(String(message)) as Record<string, unknown>).setup) {
          setups++;
          frame({ setupComplete: {} });
        }
      });
    });
    await page.goto('/fr/dashboard/chat');
    const avatar = page.getByRole('toolbar', {
      name: 'Déplacer l’avatar : glisser ou utiliser les flèches',
    });
    await expect(avatar).toBeVisible();
    await avatar.click();
    await expect(avatar.getByRole('button', { name: 'Activer le son' })).toHaveCount(0);
    await expect.poll(() => starts.length).toBe(1);
    const localStarts = await page.evaluate(() => window.simliFixture.localStarts);
    await page.getByRole('button', { name: 'Voix et session live' }).click();
    await page
      .getByRole('menuitem', {
        name: mode === 'direct' ? 'Session Live directe (Gemini)' : 'Session Live (Gemini)',
        exact: true,
      })
      .click();
    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner.getByRole('status')).toContainText(
      mode === 'direct' ? 'Session directe' : 'Tu parles avec LIA'
    );
    await expect.poll(() => setups).toBe(1);
    speak();
    await expect
      .poll(() =>
        frames
          .filter(frame => Buffer.isBuffer(frame))
          .reduce((bytes, frame) => bytes + frame.length, 0)
      )
      .toBe(16000);
    expect(await page.evaluate(() => window.simliFixture.localStarts)).toBe(localStarts);
    expect(starts).toHaveLength(1);
    expect(releases).toHaveLength(0);
    expect(frames).not.toContain('DONE');
    await banner.getByRole('button', { name: 'Mettre la session en veille' }).click();
    await expect(avatar).toHaveCount(0);
    await expect.poll(() => releases.length).toBe(1);
    expect(frames).toContain('DONE');
    await banner.getByRole('button', { name: 'Réveiller', exact: true }).click();
    await expect(banner.getByRole('status')).toContainText(
      mode === 'direct' ? 'Session directe' : 'Tu parles avec LIA'
    );
    await expect(avatar).toBeVisible();
    await avatar.click();
    await expect(avatar.getByRole('button', { name: 'Activer le son' })).toHaveCount(0);
    await expect.poll(() => starts.length).toBe(2);
    await expect.poll(() => setups).toBe(2);
    speak();
    await expect
      .poll(() =>
        frames
          .filter(frame => Buffer.isBuffer(frame))
          .reduce((bytes, frame) => bytes + frame.length, 0)
      )
      .toBe(32000);
    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect(avatar).toHaveCount(0);
    await expect.poll(() => releases.length).toBe(2);
    expect(standbyBodies.map(body => body.url)).toEqual(['standby', 'wake']);
  });
}

test('a Live started cold — comments off, nothing clicked on the avatar — unlocks its stream itself and owns the next production', async ({
  page,
  context,
  authenticate,
  mockApi,
}) => {
  await context.grantPermissions(['microphone']);
  const frames = await installSimliPeer(page);
  const starts: unknown[] = [];
  const releases: unknown[] = [];
  const ends: unknown[] = [];
  await authenticate({ voice_enabled: false, speaking_avatar_enabled: true });
  await mockApi([...routes([], ends), ...avatarRoutes(starts, releases)]);
  await page.route('**/models/wake/**', route => route.fulfill({ status: 404, body: '' }));
  let speak: () => void = () => {
    throw new Error('provider_not_connected');
  };
  let setups = 0;
  await page.routeWebSocket(/generativelanguage\.googleapis\.com/, ws => {
    const frame = (payload: unknown) => ws.send(Buffer.from(JSON.stringify(payload)));
    speak = () =>
      frame({
        serverContent: {
          modelTurn: {
            parts: [
              {
                inlineData: {
                  mimeType: 'audio/pcm;rate=24000',
                  data: Buffer.from(spokenWave(), 'base64').subarray(44).toString('base64'),
                },
              },
            ],
          },
          generationComplete: true,
          turnComplete: true,
        },
      });
    ws.onMessage(message => {
      if ((JSON.parse(String(message)) as Record<string, unknown>).setup) {
        setups++;
        frame({ setupComplete: {} });
      }
    });
  });
  await page.goto('/fr/dashboard/chat');
  const avatar = page.getByRole('toolbar', {
    name: 'Déplacer l’avatar : glisser ou utiliser les flèches',
  });
  // Comments are off: no avatar window, no session, nothing to click.
  await expect(avatar).toHaveCount(0);
  expect(starts).toHaveLength(0);
  await page.getByRole('button', { name: 'Voix et session live' }).click();
  await page.getByRole('menuitem', { name: 'Session Live directe (Gemini)', exact: true }).click();
  const banner = page.getByRole('region', { name: 'Session live' });
  await expect(banner.getByRole('status')).toContainText('Session directe');
  await expect(avatar).toBeVisible();
  await expect.poll(() => setups).toBe(1);
  await expect.poll(() => starts.length).toBe(1);
  // The person only speaks from here on. The stream arrives after the
  // gesture that started the Live; that gesture is what unlocks it (measured
  // 2026-10-04: « Activer le son » stayed for the whole session and every
  // reply played locally).
  await expect(avatar.getByRole('button', { name: 'Activer le son' })).toHaveCount(0, {
    timeout: 15_000,
  });
  const bytes = () =>
    frames
      .filter(frame => Buffer.isBuffer(frame))
      .reduce((total, frame) => total + frame.length, 0);
  speak();
  // Whatever the first reply's destination, the production after it is Simli's.
  await page.waitForTimeout(1500);
  speak();
  await expect.poll(bytes, { timeout: 15_000 }).toBeGreaterThanOrEqual(16000);
  expect(releases).toHaveLength(0);
  expect(frames).not.toContain('DONE');
  await banner.getByRole('button', { name: 'Terminer la session live' }).click();
  await expect(avatar).toHaveCount(0);
  await expect.poll(() => releases.length).toBe(1);
  expect(frames).toContain('DONE');
});

test.describe('chat live session', () => {
  test('keeps Live delegated turns and the closing card in their original discussion', async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await context.grantPermissions(['microphone']);
    const user = await authenticate({ language: 'fr' });
    const fixture = discussionFixture(user.id, { annexTitle: 'Voyage' });
    const startBodies: unknown[] = [];
    const endBodies: unknown[] = [];
    const mint = Promise.withResolvers<void>();
    await mockApi([
      ...routes([], endBodies),
      ...fixture.routes,
      { url: '**/api/v1/config', json: { ...APP_CONFIG, conversations: fixture.rules } },
      {
        url: '**/api/v1/live/sessions',
        method: 'POST',
        handler: async (route, signal) => {
          startBodies.push(route.request().postDataJSON());
          if (!(await waitForMockGate(mint.promise, signal))) return;
          await route.fulfill({
            json: {
              ...START,
              ...liveSessionDeadlines(
                START.session_max_minutes,
                LIVE_CONFIG.connect_window_seconds
              ),
              conversation_id: ANNEX_DISCUSSION_ID,
            },
          });
        },
      },
    ]);
    const results: unknown[] = [];
    let ask: (() => void) | undefined;
    await page.routeWebSocket(/generativelanguage\.googleapis\.com/, socket => {
      const frame = (payload: unknown) => socket.send(Buffer.from(JSON.stringify(payload)));
      socket.onMessage(message => {
        const received = JSON.parse(String(message)) as Record<string, unknown>;
        if (received.setup) {
          frame({ setupComplete: {} });
          ask = () =>
            frame({
              toolCall: {
                functionCalls: [
                  {
                    id: 'annex-turn',
                    name: 'send_to_lia',
                    args: { request: 'Recherche Live annexe' },
                  },
                ],
              },
            });
        }
        if (received.toolResponse) results.push(received.toolResponse);
      });
    });
    await page.goto(`/fr/dashboard/chat?conversation=${ANNEX_DISCUSSION_ID}`);
    const annex = page.getByRole('button', { name: 'Discussions — Voyage', exact: true });
    await page.getByRole('button', { name: 'Voix et session live' }).click();
    await page.getByRole('menuitem', { name: 'Session Live (Gemini)' }).click();
    await expect.poll(() => startBodies.length).toBe(1);
    expect(startBodies).toMatchObject([
      { conversation_id: ANNEX_DISCUSSION_ID, conversation_revision: 0 },
    ]);

    await annex.click();
    await page
      .getByRole('dialog', { name: 'Discussions', exact: true })
      .getByRole('button', { name: 'Principale', exact: true })
      .click();
    await expect(page.getByText('Historique principal')).toBeVisible();
    mint.resolve();
    await expect.poll(() => ask !== undefined).toBe(true);
    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner.getByText('Session Live dans « Voyage »')).toBeVisible();
    ask?.();
    await expect.poll(() => results.length).toBe(1);
    expect(fixture.turns).toMatchObject([
      {
        message: 'Recherche Live annexe',
        conversation_id: ANNEX_DISCUSSION_ID,
        conversation_revision: 0,
        live_session_id: SESSION,
      },
    ]);
    expect(JSON.stringify(results[0])).toContain('Réponse dans la bonne discussion');
    await expect(page.getByText('Recherche Live annexe')).toHaveCount(0);
    await expect(page.getByText('Réponse dans la bonne discussion')).toHaveCount(0);
    const returnToOrigin = banner.getByRole('button', { name: 'Ouvrir cette discussion' });
    await expect(page.getByRole('group', { name: /^Yeux expressifs de LIA/ })).toBeVisible();
    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 900 });
      await returnToOrigin.click({ trial: true, timeout: 10_000 });
    }
    await returnToOrigin.click();
    await expect(annex).toBeVisible();
    await expect(page.getByText('Réponse dans la bonne discussion')).toBeVisible();
    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect(page.getByTestId('live-session-summary')).toBeVisible();
    expect(endBodies).toHaveLength(1);
  });

  test('starts, delegates a spoken request, answers the voice, ends with the card', async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await context.grantPermissions(['microphone']);
    await authenticate();
    const chatBodies: Array<Record<string, unknown>> = [];
    const endBodies: unknown[] = [];
    await mockApi(routes(chatBodies, endBodies));

    const toolResponses: Array<Record<string, unknown>> = [];
    await page.routeWebSocket(/generativelanguage\.googleapis\.com/, ws => {
      // A Buffer is sent as a BINARY frame — the provider's own shape.
      const frame = (payload: unknown) => ws.send(Buffer.from(JSON.stringify(payload)));
      ws.onMessage(message => {
        const received = JSON.parse(String(message)) as Record<string, unknown>;
        if (received.setup) {
          frame({ setupComplete: {} });
          frame({ serverContent: { inputTranscription: { text: 'quoi demain ?' } } });
          frame({
            toolCall: {
              functionCalls: [
                { id: 'c1', name: 'send_to_lia', args: { request: 'Quoi demain ?' } },
              ],
            },
          });
        }
        if (received.toolResponse) {
          toolResponses.push(received.toolResponse as Record<string, unknown>);
          // The model turn's usage, as measured on a real session (ADR-300 wave 3):
          // the banner's meter counts it on the person's key.
          frame({
            usageMetadata: {
              promptTokenCount: 1227,
              responseTokenCount: 68,
              totalTokenCount: 1295,
              promptTokensDetails: [
                { modality: 'TEXT', tokenCount: 974 },
                { modality: 'AUDIO', tokenCount: 198 },
              ],
              responseTokensDetails: [{ modality: 'AUDIO', tokenCount: 48 }],
              thoughtsTokenCount: 115,
            },
          });
        }
      });
    });

    await page.goto('/fr/dashboard/chat');
    // Wave 2 (A1): the entry is the header's voice menu, one icon for the two voices.
    const voiceMenu = page.getByRole('button', { name: 'Voix et session live' });
    await expect(voiceMenu).toBeVisible();
    await voiceMenu.click();
    await page.getByRole('menuitem', { name: 'Session Live (Gemini)' }).click();

    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner).toBeVisible();
    await expect(banner.getByRole('button', { name: 'Terminer la session live' })).toBeVisible();

    // The delegated request: a user bubble with the request, the answer streams.
    await expect(page.getByText('Quoi demain ?').first()).toBeVisible();
    await expect(page.getByText('Deux réunions demain.').first()).toBeVisible();
    await expect.poll(() => chatBodies.length).toBe(1);
    expect(chatBodies[0]).toMatchObject({
      message: 'Quoi demain ?',
      live_session_id: SESSION,
      spoken_text: 'quoi demain ?',
    });

    // The voice is handed the flattened answer.
    await expect.poll(() => toolResponses.length).toBe(1);
    expect(JSON.stringify(toolResponses[0])).toContain('Deux réunions demain.');
    expect(JSON.stringify(toolResponses[0])).toContain('"id":"c1"');
    // ... with the delivery note of the register the answer wore, as its own field.
    expect(JSON.stringify(toolResponses[0])).toContain('"tone":"LIA said this warmly."');

    // The composer is closed while the session runs and says why.
    await expect(
      page.getByPlaceholder('La session live est en cours', { exact: false })
    ).toBeVisible();

    // The meter, in the chat's vocabulary: the provider's report priced by the
    // declared tariff, indicative (ADR-300 wave 3).
    const meter = banner.getByTestId('live-meter');
    await expect(meter).toContainText('1 227 IN');
    await expect(meter).toContainText('183 OUT');
    await expect(meter).toContainText('0,0023 €');
    await expect(meter).toContainText('contexte 1 295');

    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect(banner).toHaveCount(0);
    await expect.poll(() => endBodies.length).toBe(1);
    expect(endBodies[0]).toEqual({
      outcome: 'ended',
      detail: null,
      provider_conversation_id: null,
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });
    const card = page.getByTestId('live-session-summary');
    await expect(card).toBeVisible();
    await expect(card).toContainText('terminée par toi');
    await expect(card).toContainText('0,0012 €');
  });

  test('a DIRECT session answers the voice through the tool door and never the chat', async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await context.grantPermissions(['microphone']);
    await authenticate();
    const chatBodies: Array<Record<string, unknown>> = [];
    const endBodies: unknown[] = [];
    const startBodies: unknown[] = [];
    const toolBodies: unknown[] = [];
    const turnBodies: unknown[] = [];
    await mockApi(routes(chatBodies, endBodies, startBodies, toolBodies, turnBodies, 'scheduled'));

    const toolResponses: Array<Record<string, unknown>> = [];
    await page.routeWebSocket(/generativelanguage\.googleapis\.com/, ws => {
      const frame = (payload: unknown) => ws.send(Buffer.from(JSON.stringify(payload)));
      ws.onMessage(message => {
        const received = JSON.parse(String(message)) as Record<string, unknown>;
        if (received.setup) {
          frame({ setupComplete: {} });
          frame({ serverContent: { inputTranscription: { text: 'quoi demain ?' } } });
          // The model calls LIA's own tool, declared on the session's setup.
          frame({
            toolCall: {
              functionCalls: [{ id: 'c1', name: 'get_events_tool', args: { query: 'demain' } }],
            },
          });
        }
        if (received.toolResponse) {
          toolResponses.push(received.toolResponse as Record<string, unknown>);
          frame({ serverContent: { outputTranscription: { text: 'Deux rendez-vous demain.' } } });
          frame({ serverContent: { turnComplete: true } });
        }
      });
    });

    await page.goto('/fr/dashboard/chat');
    await page.getByRole('button', { name: 'Voix et session live' }).click();
    // The third entry, after the spoken replies and the live session.
    const items = page.getByRole('menuitem');
    await expect(items).toHaveCount(2);
    await expect(items.nth(0)).toHaveText(/Session Live \(Gemini\)/);
    await expect(items.nth(1)).toHaveText(/Session Live directe \(Gemini\)/);
    await items.nth(1).click();

    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner).toBeVisible();
    await expect(banner.getByRole('status')).toContainText('Session directe');
    // The notice (ADR-301): LIA reads for the person and acts on nothing
    // while they talk; at the end their words are relayed to the chat.
    await expect(banner.getByRole('note')).toContainText(
      'relayé dans ta conversation comme un message de toi'
    );
    await expect.poll(() => startBodies.length).toBe(1);
    // The browser declares its audio transport with the mode (ADR-300
    // amendment): WebRTC on iOS, the WebSocket everywhere else — Chromium here.
    expect(startBodies[0]).toEqual({ mode: 'direct', audio_transport: 'websocket' });

    // The lookup went through the API's tool door, its text back to the voice on the same id.
    await expect.poll(() => toolBodies.length).toBe(1);
    expect(toolBodies[0]).toEqual({ name: 'get_events_tool', arguments: { query: 'demain' } });
    await expect.poll(() => toolResponses.length).toBe(1);
    expect(JSON.stringify(toolResponses[0])).toContain('le dentiste à neuf heures');
    expect(JSON.stringify(toolResponses[0])).toContain('"id":"c1"');
    expect(JSON.stringify(toolResponses[0])).toContain('"name":"get_events_tool"');
    // Nothing reached the chat: no delegated turn, no bubble of the request.
    // The exchange lives in the banner, and is handed to the record through
    // the turns door (ADR-301) — which answers no row id, so no bubble either.
    expect(chatBodies).toHaveLength(0);
    await expect(page.getByText('Quoi demain ?')).toHaveCount(0);
    await expect(banner.getByText('Deux rendez-vous demain.')).toBeVisible();
    await expect.poll(() => turnBodies.length).toBe(1);
    expect(turnBodies[0]).toMatchObject({
      user_text: 'quoi demain ?',
      assistant_text: 'Deux rendez-vous demain.',
    });
    // Stop is never offered: there is no chat turn to stop.
    await expect(
      banner.getByRole('button', { name: 'Arrêter LIA et terminer la session' })
    ).toHaveCount(0);

    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect(banner).toHaveCount(0);
    await expect.poll(() => endBodies.length).toBe(1);
    expect(endBodies[0]).toEqual({
      outcome: 'ended',
      detail: null,
      provider_conversation_id: null,
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });
    // The card says what became of the words (ADR-301): relayed to the chat
    // as the person's own turn — the fate the end answered.
    const card = page.getByTestId('live-session-summary');
    await expect(card).toBeVisible();
    await expect(card.getByTestId('live-session-relay')).toContainText(
      'Tes mots sont en cours de relais dans la conversation'
    );
  });

  test('sleeps on its door and wakes into a new provider connection (ADR-329)', async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await context.grantPermissions(['microphone']);
    await authenticate();
    const endBodies: unknown[] = [];
    const standbyBodies: Array<{ url: string; body: unknown }> = [];
    await mockApi(
      routes([], endBodies, [], [], [], null, standbyBodies, { standbys: 1, standby_seconds: 30 })
    );
    // No wake-word model here: the banner must point at its button.
    await page.route('**/models/wake/**', route => route.fulfill({ status: 404, body: '' }));

    const setups: Array<Record<string, unknown>> = [];
    let closes = 0;
    await page.routeWebSocket(/generativelanguage\.googleapis\.com/, ws => {
      const frame = (payload: unknown) => ws.send(Buffer.from(JSON.stringify(payload)));
      ws.onMessage(message => {
        const received = JSON.parse(String(message)) as Record<string, unknown>;
        if (received.setup) {
          setups.push(received.setup as Record<string, unknown>);
          frame({ setupComplete: {} });
        }
      });
      ws.onClose(() => {
        closes += 1;
      });
    });

    await page.goto('/fr/dashboard/chat');
    await page.getByRole('button', { name: 'Voix et session live' }).click();
    await page.getByRole('menuitem', { name: 'Session Live (Gemini)' }).click();
    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner.getByRole('status')).toContainText('Tu parles avec LIA');
    await expect.poll(() => setups.length).toBe(1);

    // Asleep: the provider's socket closed, the API told, the banner says what wakes it.
    await banner.getByRole('button', { name: 'Mettre la session en veille' }).click();
    await expect(banner.getByRole('status')).toContainText('En veille');
    await expect(banner.getByTestId('live-standby-note')).toContainText(
      'Touche « Réveiller » pour reprendre'
    );
    await expect(banner.getByTestId('live-standby-note')).toContainText("rien n'est facturé");
    await expect.poll(() => closes).toBe(1);
    await expect.poll(() => standbyBodies.length).toBe(1);
    expect(standbyBodies[0]).toEqual({
      url: 'standby',
      body: { reason: 'manual', provider_conversation_id: null },
    });
    // The session holds no microphone of its own while asleep.
    await expect(banner.getByRole('button', { name: 'Couper le micro' })).toHaveCount(0);

    // Awake again: a NEW connection on the setup the API rendered at the wake.
    await banner.getByRole('button', { name: 'Réveiller' }).click();
    await expect(banner.getByRole('status')).toContainText('Tu parles avec LIA');
    await expect.poll(() => setups.length).toBe(2);
    expect(standbyBodies[1]).toEqual({ url: 'wake', body: { reason: 'manual' } });
    await expect(banner.getByRole('button', { name: 'Couper le micro' })).toBeVisible();

    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect(banner).toHaveCount(0);
    await expect.poll(() => endBodies.length).toBe(1);
    const card = page.getByTestId('live-session-summary');
    await expect(card).toContainText('mise en veille 1 fois');
  });
});

test.describe('the camera of a live session (ADR-299 amendment 2026-12-04)', () => {
  /** The policy the API publishes for a model that sees, under a tariff pricing its images. */
  const VIDEO = {
    frame_interval_ms: 1000,
    max_edge_px: 768,
    jpeg_quality: 0.7,
    resolution: 'medium',
  };

  test('shows LIA the camera on the person press, sends its images, and lets it go asleep', async ({
    page,
    context,
    authenticate,
    mockApi,
  }, testInfo) => {
    await context.grantPermissions(['microphone', 'camera']);
    // Every camera track the page receives, so its release can be read after the preview left.
    await page.addInitScript(() => {
      const devices = navigator.mediaDevices;
      const open = devices.getUserMedia.bind(devices);
      window.__liaCameraTracks = [];
      devices.getUserMedia = async constraints => {
        const stream = await open(constraints);
        if (constraints?.video) window.__liaCameraTracks?.push(...stream.getVideoTracks());
        return stream;
      };
    });
    await authenticate();
    await mockApi(routes([], []));
    // Registered after the shared routes, so it answers the start: the camera's policy published.
    await mockApi([
      {
        url: '**/api/v1/live/sessions',
        method: 'POST',
        handler: async route => {
          await route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify({
              ...START,
              ...liveSessionDeadlines(
                START.session_max_minutes,
                LIVE_CONFIG.connect_window_seconds
              ),
              rates: { ...START.rates, video_input_unit_price: 1 },
              video: VIDEO,
            }),
          });
        },
      },
    ]);
    const images: Array<Record<string, unknown>> = [];
    await page.routeWebSocket(/generativelanguage\.googleapis\.com/, ws => {
      ws.onMessage(message => {
        const received = JSON.parse(String(message)) as Record<string, unknown>;
        if (received.setup) ws.send(Buffer.from(JSON.stringify({ setupComplete: {} })));
        const realtime = received.realtimeInput as Record<string, unknown> | undefined;
        if (realtime?.video) images.push(realtime);
      });
    });

    await page.goto('/fr/dashboard/chat');
    await page.getByRole('button', { name: 'Voix et session live' }).click();
    await page.getByRole('menuitem', { name: 'Session Live (Gemini)' }).click();
    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner.getByRole('status')).toContainText('Tu parles avec LIA');

    // Offered, and off until the person presses it: nothing captured, nothing sent.
    const camera = banner.getByRole('button', { name: 'Montrer ma caméra à LIA' });
    await expect(camera).toHaveAttribute('aria-pressed', 'false');
    expect(images).toHaveLength(0);
    await camera.click();
    await expect(camera).toHaveAttribute('aria-pressed', 'true');
    await expect(banner.getByLabel('Ta caméra, telle que LIA la voit')).toBeVisible();
    await expect(banner.getByText('LIA voit ta caméra')).toBeVisible();

    // JPEG images, with the detail asked — the first at once, then one a second.
    await expect.poll(() => images.length, { timeout: 10_000 }).toBeGreaterThanOrEqual(2);
    const first = images[0] as {
      video: { mimeType: string; data: string };
      mediaResolution: unknown;
    };
    expect(first.video.mimeType).toBe('image/jpeg');
    expect(first.video.data.startsWith('/9j/')).toBe(true);
    // The MediaResolution message, never the bare enum: a real session closes on that (1007).
    expect(first.mediaResolution).toEqual({ level: 'MEDIA_RESOLUTION_MEDIUM' });
    await keepShot(page, 'live-camera-on-1280.png');

    const scan = await scanPage(
      page,
      testInfo,
      'chat (live camera on)',
      '[data-testid="live-banner"]'
    );
    expect(
      scan.blocking,
      `axe violations, the live banner with its camera:\n${scan.summary}`
    ).toHaveLength(0);

    // On a phone the banner holds the preview without a horizontal scroll.
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(banner.getByLabel('Ta caméra, telle que LIA la voit')).toBeVisible();
    // The layout the resize produced, never the frame in between: the companion's dock
    // re-measures on the resize event and the page re-renders after it, so its desktop place
    // lingers one frame (measured: an extra-large BIP 3D then reaches 502 px of 390).
    await page.evaluate(
      () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    );
    await expectNoOverflow(page, 'live banner with its camera @390px');
    await keepShot(page, 'live-camera-on-390.png');

    // Asleep, the camera goes with the socket: no preview, no control, its track ended.
    await banner.getByRole('button', { name: 'Mettre la session en veille' }).click();
    await expect(banner.getByRole('status')).toContainText('En veille');
    await expect(banner.getByLabel('Ta caméra, telle que LIA la voit')).toHaveCount(0);
    await expect(banner.getByRole('button', { name: 'Montrer ma caméra à LIA' })).toHaveCount(0);
    await expect
      .poll(() =>
        page.evaluate(() => (window.__liaCameraTracks ?? []).map(track => track.readyState))
      )
      .toEqual(['ended']);
  });
});

test('a start refused for a session held elsewhere offers to end it, then starts', async ({
  page,
  context,
  authenticate,
  mockApi,
}) => {
  // One voice session at a time (owner rule 2026-12-16): nothing starts beside an
  // awake session; the person ends it on their word, never automatically.
  await context.grantPermissions(['microphone']);
  await authenticate();
  await mockApi(routes([], []));
  const starts: number[] = [];
  const endedCurrent: string[] = [];
  await page.route('**/api/v1/live/sessions', async (route, request) => {
    if (request.method() !== 'POST') return route.fallback();
    starts.push(starts.length + 1);
    if (starts.length > 1) return route.fallback();
    await route.fulfill({
      status: 409,
      contentType: 'application/json',
      body: JSON.stringify({
        detail: { code: 'session_in_progress', message: 'A live session is already open.' },
      }),
    });
  });
  await page.route('**/api/v1/live/sessions/current/end', async route => {
    endedCurrent.push(route.request().method());
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        summary_message_id: null,
        duration_seconds: 42,
        delegations: 0,
        voice_turns: 0,
        extensions: 0,
        usage: null,
        relay: null,
        standbys: 0,
        standby_seconds: 0,
      }),
    });
  });
  await page.routeWebSocket(/generativelanguage\.googleapis\.com/, ws => {
    ws.onMessage(message => {
      const received = JSON.parse(String(message)) as Record<string, unknown>;
      if (received.setup) ws.send(Buffer.from(JSON.stringify({ setupComplete: {} })));
    });
  });

  await page.goto('/fr/dashboard/chat');
  const voiceMenu = page.getByRole('button', { name: 'Voix et session live' });
  await voiceMenu.click();
  await page.getByRole('menuitem', { name: 'Session Live (Gemini)' }).click();

  const refusal = page.getByText(
    'Une session live est déjà en cours sur ce compte (peut-être sur un autre appareil).'
  );
  await expect(refusal).toBeVisible();
  await page.getByRole('button', { name: 'Terminer cette session' }).click();
  await expect(
    page.getByText('La session est terminée : tu peux en lancer une nouvelle.')
  ).toBeVisible();
  expect(endedCurrent).toEqual(['POST']);
  // The refusal leaves with its action; the next press meets the header, not its exit.
  await expect(refusal).toBeHidden();

  await voiceMenu.click();
  await page.getByRole('menuitem', { name: 'Session Live (Gemini)' }).click();
  const banner = page.getByRole('region', { name: 'Session live' });
  await expect(banner.getByRole('button', { name: 'Terminer la session live' })).toBeVisible();
  // The banner shows from the click; the start request leaves after the audio warms up.
  await expect.poll(() => starts.length).toBe(2); // the refused start, then the one that opened
  await banner.getByRole('button', { name: 'Terminer la session live' }).click();
});
