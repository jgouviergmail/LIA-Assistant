/**
 * Chat journey — the live mode on GPT-Live (ADR-299, wave 2 A9), hermetic.
 *
 * The provider is played by a fake `RTCPeerConnection` installed before the
 * page's scripts run: it hands out an offer, opens the `oai-events` data
 * channel once the answer is set, emits the person's transcript and a
 * `session.delegation.created` that carries NO text (the documented shape),
 * and records what the page appends. The API is mocked (connectors, config,
 * start with `connection: offer`, the OFFER EXCHANGE, turns, end, chat
 * stream). Proves in a real browser tree that:
 *  - the session opens through the API's offer exchange with the nonce;
 *  - the request is composed from the input transcript and lands in the
 *    thread as a user bubble, its answer streams;
 *  - the answer goes back to the voice as `session.commentary.append`;
 *  - End asks `session.close` and posts the outcome;
 *  - a model that sees (GPT-Live-1.2, ADR-299 amendment 2026-12-18) gets the
 *    person's camera as a TRACK: a send-only video transceiver negotiated in
 *    the offer, the camera's own track put on its sender and taken back with
 *    no new offer, each change told by a silent `session.thinking.append`, and
 *    the shared seconds billed by the meter at the camera's rate.
 *
 * No backend, LLM, or paid provider is contacted.
 */
import { test, expect, type MockRoute } from '../fixtures';
import { liveSessionDeadlines } from '../fixtures/live';
import { avatarRoutes, installSimliPeer } from '../fixtures/simli';

declare global {
  interface Window {
    /** What the page sent on the fake provider's events channel. */
    __liveSent?: Array<Record<string, unknown>>;
    /** What the page put on the camera's sender: a track's kind, or null taken back. */
    __videoTracks?: Array<string | null>;
    /** Each bound the page set on the camera's sender: its first encoding. */
    __videoBounds?: Array<Record<string, unknown>>;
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

const SESSION = 'b'.repeat(32);
const CONVERSATION_ID = '00000000-0000-4000-8000-00000000c002';
const NONCE = 'n'.repeat(43);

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

const CAPABILITIES = {
  async_delegation: true,
  delivery_scheduling: false,
  reports_idle: false,
  cancels_on_interruption: false,
  configurable_vad: false,
  resumes: false,
  thinking: false,
};

const START = {
  session_id: SESSION,
  provider: 'openai',
  model: 'gpt-live-1',
  run_id: `live_session_${SESSION}`,
  credential: NONCE,
  connection: 'offer',
  session_max_minutes: 30,
  idle_timeout_seconds: 300,
  setup: {},
  preferences: {
    interruptions: true,
    end_of_speech: 'normal',
    result_delivery: 'interrupt',
  },
  capabilities: CAPABILITIES,
  delegation_tool_name: 'send_to_lia',
  delegation_timeout_seconds: 90,
  delegation_result_max_tokens: 600,
  turn_text_max_chars: 4000,
  rates: {
    pricing_unit: 'per_audio_minute',
    input_unit_price: 0.05,
    output_unit_price: 0,
    audio_input_unit_price: null,
    audio_output_unit_price: null,
    usd_eur_rate: 0.9,
  },
  session_budget_eur: null,
};

const LIVE_CONFIG = {
  session_max_minutes: 30,
  connect_window_seconds: 60,
  idle_timeout_seconds: 300,
  hidden_grace_seconds: 20,
  delegation_timeout_seconds: 90,
  delegation_result_max_tokens: 600,
  delegation_tool_name: 'send_to_lia',
  turn_text_max_chars: 4000,
  delegation_lines: { timed_out: 'T', result_cut: 'C', superseded: 'X', empty_request: 'E' },
  session_max_bounds: { min: 1, max: 240 },
  idle_timeout_bounds: { min: 5, max: 3600 },
  unlimited_value: 0,
  tone_lines: {},
};

/** GPT-Live-1.2's session: a model that sees, its camera priced by the minute shared. */
const SEEING_START = {
  ...START,
  model: 'gpt-live-1.2',
  capabilities: { ...CAPABILITIES, video_input: true },
  rates: { ...START.rates, video_input_unit_price: 0.02 },
  video: { frame_interval_ms: 1000, max_edge_px: 768, jpeg_quality: 0.7, resolution: 'medium' },
};
const SEEING_CONFIG = {
  ...LIVE_CONFIG,
  camera_lines: { camera_shared: 'CAMERA SHARED', camera_stopped: 'CAMERA STOPPED' },
};

function sseAnswer(text: string): string {
  return (
    `data: ${JSON.stringify({ type: 'token', content: text, metadata: null })}\n\n` +
    'data: {"type":"done","content":"","metadata":null}\n\n'
  );
}

function routes(
  chatBodies: Array<Record<string, unknown>>,
  offerBodies: Array<Record<string, unknown>>,
  endBodies: unknown[]
): MockRoute[] {
  return [
    { url: '**/api/v1/config', json: APP_CONFIG },
    {
      url: '**/api/v1/live/connectors',
      json: {
        connectors: [
          {
            provider: 'openai',
            connector_type: 'gpt_live',
            status: 'active',
            settings: {
              model: 'gpt-live-1',
              voice: 'quartz',
              thinking_level: null,
              idle_timeout_seconds: 300,
              session_max_minutes: 30,
            },
            model_settings: {},
            functionally_verified: true,
            capabilities: CAPABILITIES,
            active: true,
          },
        ],
        active_provider: 'openai',
      },
    },
    { url: '**/api/v1/live/config', json: LIVE_CONFIG },
    {
      url: '**/api/v1/live/sessions',
      method: 'POST',
      handler: route =>
        route.fulfill({
          json: {
            ...START,
            ...liveSessionDeadlines(START.session_max_minutes, LIVE_CONFIG.connect_window_seconds),
          },
        }),
    },
    {
      url: `**/api/v1/live/sessions/${SESSION}/offer`,
      method: 'POST',
      handler: async route => {
        offerBodies.push((route.request().postDataJSON() ?? {}) as Record<string, unknown>);
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ sdp: 'v=0\r\no=- 1 1 IN IP4 0.0.0.0\r\ns=answer\r\n' }),
        });
      },
    },
    {
      url: `**/api/v1/live/sessions/${SESSION}/turns`,
      method: 'POST',
      json: { user_message_id: null, assistant_message_id: null },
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
            summary_message_id: 'sum2',
            duration_seconds: 40,
            delegations: 1,
            voice_turns: 0,
            extensions: 0,
            usage: {
              tokens_in: 10,
              tokens_out: 5,
              tokens_cache: 0,
              cost_eur: 0.0021,
              google_api_requests: 0,
            },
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
        created_at: '2026-09-19T09:00:00Z',
        updated_at: '2026-09-19T09:00:00Z',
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

/**
 * The fake peer connection, installed before any page script: the offer's
 * SDP is a fixed string, the channel opens once the answer is set, and the
 * provider's events are played on it. What the page sends is kept on
 * `window.__liveSent` for the test to read.
 */
const FAKE_WEBRTC = `
(() => {
  const sent = [];
  window.__liveSent = sent;
  class FakeChannel extends EventTarget {
    constructor(label) {
      super();
      this.label = label;
      this.readyState = 'connecting';
      this.onopen = null; this.onclose = null; this.onerror = null; this.onmessage = null;
    }
    send(data) {
      const event = JSON.parse(data);
      sent.push(event);
      if (event.type === 'session.close') {
        setTimeout(() => this.emit({ type: 'session.closed', reason: 'close_requested', usage: { seconds: 40 } }), 20);
      }
    }
    close() { this.readyState = 'closed'; }
    emit(event) { this.onmessage && this.onmessage({ data: JSON.stringify(event) }); }
    open() { this.readyState = 'open'; this.onopen && this.onopen(); }
  }
  class FakePeer extends EventTarget {
    constructor() {
      super();
      this.channels = [];
      this.transceivers = [];
      this.localDescription = null;
      this.remoteDescription = null;
      this.iceGatheringState = 'complete';
      this.connectionState = 'new';
      this.ontrack = null;
      this.onconnectionstatechange = null;
    }
    createDataChannel(label) { const c = new FakeChannel(label); this.channels.push(c); window.__liveChannel = c; return c; }
    addTrack() {}
    // The camera's sender: what the page puts on it is kept on window.__videoTracks.
    addTransceiver(kind, init) {
      const tracks = [];
      const bounds = [];
      window.__videoTracks = tracks;
      window.__videoBounds = bounds;
      let encodings = [{ active: true }];
      const transceiver = {
        kind,
        direction: init && init.direction,
        currentDirection: null,
        sender: {
          getParameters() { return { encodings: encodings.map(e => ({ ...e })) }; },
          async setParameters(p) { encodings = p.encodings; bounds.push({ ...p.encodings[0] }); },
          async replaceTrack(track) { tracks.push(track ? track.kind : null); },
        },
      };
      this.transceivers.push(transceiver);
      return transceiver;
    }
    async createOffer() { return { type: 'offer', sdp: 'v=0\\r\\no=- 1 1 IN IP4 0.0.0.0\\r\\ns=offer\\r\\n' }; }
    async setLocalDescription(d) { this.localDescription = d; }
    async setRemoteDescription(d) {
      this.remoteDescription = d;
      // The provider's answer keeps the camera send-only: it takes the video.
      for (const transceiver of this.transceivers) transceiver.currentDirection = 'sendonly';
      const channel = this.channels[0];
      setTimeout(() => {
        channel.open();
        channel.emit({ type: 'session.started', session: { id: 'live_1' } });
        // The person's words, then the model's own delegation (no text in it).
        channel.emit({ type: 'session.input_transcript.delta', delta: 'quoi ', start_ms: 100, end_ms: 400 });
        channel.emit({ type: 'session.input_transcript.delta', delta: 'demain ?', start_ms: 400, end_ms: 900 });
        channel.emit({ type: 'session.delegation.created', event_id: 'e1', offset_ms: 1200, delegation: { id: 'd1', type: 'delegation', target: 'client' } });
        // The provider's usage tick (ADR-300 wave 3): the seconds the meter bills.
        channel.emit({ type: 'session.usage.updated', usage: { seconds: 90 }, context_window: { usage_ratio: 0.12 } });
      }, 10);
    }
    close() { this.connectionState = 'closed'; }
  }
  window.RTCPeerConnection = FakePeer;
})();
`;

test.describe('chat live session on GPT-Live', () => {
  test('captures a real borrowed native track continuously into Simli without local duplication', async ({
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
    const user = await authenticate({ voice_enabled: true, speaking_avatar_enabled: true });
    await mockApi([
      ...routes([], [], ends),
      ...avatarRoutes(starts, releases),
      {
        url: '**/api/v1/auth/me/voice-preference',
        method: 'PATCH',
        handler: async route => {
          user.voice_enabled = false;
          await route.fulfill({ json: { voice_enabled: false } });
        },
      },
      {
        url: `**/api/v1/live/sessions/${SESSION}/offer`,
        method: 'POST',
        handler: async route => {
          const body = route.request().postDataJSON() as { sdp: string };
          const sdp = await page.evaluate(
            sdp => window.simliFixture.answer(sdp, 'native'),
            body.sdp
          );
          await route.fulfill({ json: { sdp } });
        },
      },
    ]);
    await page.goto('/fr/dashboard/chat');
    const avatar = page.getByRole('toolbar', {
      name: 'Déplacer l’avatar : glisser ou utiliser les flèches',
    });
    await expect(avatar).toBeVisible();
    await avatar.click();
    await expect(avatar.getByRole('button', { name: 'Activer le son' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Voix et session live' }).click();
    await page.getByRole('menuitem', { name: 'Session Live (OpenAI)' }).click();
    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner.getByRole('status')).toContainText('Tu parles avec LIA');
    await expect
      .poll(() => page.evaluate(() => window.simliFixture.captureFrames))
      .toBeGreaterThan(2);
    const localStarts = await page.evaluate(() => window.simliFixture.localStarts);
    // Below the ElevenLabs SDK analysis threshold; capture must still preserve it.
    const weak = Array.from({ length: 16000 }, (_, n) =>
      Math.round(250 * Math.sin((2 * Math.PI * 700 * n) / 16000))
    );
    const pcm = Buffer.alloc(weak.length * 2);
    weak.forEach((sample, n) => pcm.writeInt16LE(sample, n * 2));
    await page.evaluate(bytes => window.simliFixture.pcm(bytes, 'native'), [...pcm]);
    try {
      await expect
        .poll(() => page.evaluate(() => window.simliFixture.capturePeak))
        .toBeGreaterThan(0);
    } catch (error) {
      console.log(
        'native synthetic peer diagnostics',
        await page.evaluate(() => window.simliFixture.nativeDiagnostics())
      );
      throw error;
    }
    await expect
      .poll(() => frames.filter(frame => Buffer.isBuffer(frame)).length)
      .toBeGreaterThan(3);
    expect(starts).toHaveLength(1);
    expect(releases).toHaveLength(0);
    expect(frames).not.toContain('DONE');
    const samples = frames
      .filter(frame => Buffer.isBuffer(frame))
      .flatMap(frame => {
        const buffer = frame as Buffer;
        return Array.from({ length: buffer.length / 2 }, (_, n) =>
          Math.abs(buffer.readInt16LE(n * 2))
        );
      });
    expect(Math.max(...samples)).toBeGreaterThan(0);
    expect(Math.max(...samples)).toBeLessThan(1000);
    expect(await page.evaluate(() => window.simliFixture.localStarts)).toBe(localStarts);
    expect(await page.locator('audio:not([muted])').count()).toBe(0);
    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect.poll(() => ends.length).toBe(1);
    expect(ends[0]).not.toHaveProperty('audio_diagnostics'); // No local PCM worklet received a chunk.
    expect(await page.evaluate(() => window.simliFixture.borrowedStops)).toBe(0);
    await expect.poll(() => releases.length).toBe(1);
    await page.evaluate(() => window.simliFixture.close('native'));
  });
  test('opens through the offer exchange, composes the request, appends the answer, ends', async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await context.grantPermissions(['microphone']);
    await authenticate();
    const chatBodies: Array<Record<string, unknown>> = [];
    const offerBodies: Array<Record<string, unknown>> = [];
    const endBodies: unknown[] = [];
    await mockApi(routes(chatBodies, offerBodies, endBodies));
    await page.addInitScript(FAKE_WEBRTC);

    await page.goto('/fr/dashboard/chat');
    const voiceMenu = page.getByRole('button', { name: 'Voix et session live' });
    await expect(voiceMenu).toBeVisible();
    await voiceMenu.click();
    await page.getByRole('menuitem', { name: 'Session Live (OpenAI)' }).click();

    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner).toBeVisible();

    // The offer left with the nonce, and the session is live once the channel opened.
    await expect.poll(() => offerBodies.length).toBe(1);
    expect(offerBodies[0]).toMatchObject({ credential: NONCE });
    expect(String(offerBodies[0].sdp)).toContain('s=offer');

    // The request composed from the transcript reaches the chat, stamped with the session.
    await expect(page.getByText('quoi demain ?').first()).toBeVisible();
    await expect(page.getByText('Deux réunions demain.').first()).toBeVisible();
    await expect.poll(() => chatBodies.length).toBe(1);
    expect(chatBodies[0]).toMatchObject({
      message: 'quoi demain ?',
      live_session_id: SESSION,
      spoken_text: 'quoi demain ?',
    });

    // The answer goes back to the voice as spoken commentary on the delegation.
    const sent = () => page.evaluate(() => window.__liveSent ?? []);
    await expect
      .poll(async () =>
        (await sent()).some(
          e =>
            (e as { type: string }).type === 'session.commentary.append' &&
            (e as { delegation_id: string }).delegation_id === 'd1' &&
            String((e as { content: string }).content).includes('Deux réunions demain.')
        )
      )
      .toBe(true);

    // The meter of a minute-billed model: the clock (the provider's 90 s) priced
    // per minute, and the share of the context window (ADR-300 wave 3).
    const meter = banner.getByTestId('live-meter');
    await expect(meter).toContainText('⏱ 1:30');
    await expect(meter).toContainText('0,0675 €');
    await expect(meter).toContainText('contexte 12 %');

    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect(banner).toHaveCount(0);
    await expect.poll(() => endBodies.length).toBe(1);
    expect(endBodies[0]).toEqual({
      outcome: 'ended',
      detail: null,
      provider_conversation_id: null,
      opening: expect.objectContaining({ minted_ms: expect.any(Number) }),
    });
    expect((await sent()).some(e => (e as { type: string }).type === 'session.close')).toBe(true);
    const card = page.getByTestId('live-session-summary');
    await expect(card).toBeVisible();
    await expect(card).toContainText('0,0021 €');
  });

  test('shares the camera of a model that sees as a track, tells the model, bills its minutes', async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await context.grantPermissions(['microphone', 'camera']);
    await authenticate();
    const endBodies: unknown[] = [];
    await mockApi([
      ...routes([], [], endBodies),
      { url: '**/api/v1/live/config', json: SEEING_CONFIG },
      {
        url: '**/api/v1/live/sessions',
        method: 'POST',
        handler: route =>
          route.fulfill({
            json: {
              ...SEEING_START,
              ...liveSessionDeadlines(
                START.session_max_minutes,
                LIVE_CONFIG.connect_window_seconds
              ),
            },
          }),
      },
    ]);
    await page.addInitScript(FAKE_WEBRTC);

    await page.goto('/fr/dashboard/chat');
    await page.getByRole('button', { name: 'Voix et session live' }).click();
    await page.getByRole('menuitem', { name: 'Session Live (OpenAI)' }).click();
    const banner = page.getByRole('region', { name: 'Session live' });
    await expect(banner.getByRole('status')).toContainText('Tu parles avec LIA');
    const meter = banner.getByTestId('live-meter');
    // The provider's 90 s at 0.05 $ a minute, 0.9 € the dollar: the voice alone.
    await expect(meter).toContainText('0,0675 €');

    const tracks = () => page.evaluate(() => window.__videoTracks ?? []);
    const notices = async () =>
      (await page.evaluate(() => window.__liveSent ?? [])).filter(
        event => event.type === 'session.thinking.append' && event.delegation_id === null
      );
    // Negotiated, never opened: nothing is on the camera's sender before the press.
    expect(await tracks()).toEqual([]);

    const camera = banner.getByRole('button', { name: 'Montrer ma caméra à LIA' });
    await camera.click();
    await expect(camera).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByText('LIA voit ta caméra')).toBeVisible();
    // The camera's own track on the connection, and the model told, silently.
    await expect.poll(tracks).toEqual(['video']);
    // Held to the published pace before it travelled: one image a second, never enlarged.
    const bounds = await page.evaluate(() => window.__videoBounds ?? []);
    expect(bounds).toEqual([expect.objectContaining({ maxFramerate: 1 })]);
    expect(bounds[0].scaleResolutionDownBy).toBeGreaterThanOrEqual(1);
    await expect.poll(async () => (await notices()).map(e => e.content)).toEqual(['CAMERA SHARED']);
    // Each second shared adds the camera's 0.02 $ a minute to the meter.
    await expect.poll(() => meter.innerText(), { timeout: 10_000 }).not.toContain('0,0675 €');

    await camera.click();
    await expect(camera).toHaveAttribute('aria-pressed', 'false');
    await expect.poll(tracks).toEqual(['video', null]);
    await expect
      .poll(async () => (await notices()).map(e => e.content))
      .toEqual(['CAMERA SHARED', 'CAMERA STOPPED']);

    await banner.getByRole('button', { name: 'Terminer la session live' }).click();
    await expect(banner).toHaveCount(0);
    await expect.poll(() => endBodies.length).toBe(1);
  });
});
