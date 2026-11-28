/** Native private controller in a hermetic browser: fresh owners, closure and per-repetition usage. */
import type { Page, WebSocketRoute } from '@playwright/test';
import { test, expect, idleNotificationStream, type MockRoute } from '../fixtures';
import { theatreAttempt, theatreWorkspace } from '../fixtures/training';
import { COFFEE_CARD, languageAttempt, languageStoreRoutes, learner } from '../fixtures/language';
import en from '../../locales/en/translation.json';
import { trainingLiveConfig, trainingLiveStart } from '../fixtures/training-live';
import { spokenWave } from '../fixtures/simli';
import type { TrainingLiveStart } from '../../src/lib/live/types';
import type {
  TrainingAttempt,
  TrainingLiveSegment,
  TrainingLiveStatus,
  TrainingReceipt,
} from '../../src/types/training';

test.use({
  launchOptions: { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] },
});
test.skip(
  ({ browserName }) => browserName !== 'chromium',
  'Native fake microphone is Chromium-only'
);

type MockApi = (routes: MockRoute[]) => Promise<void>;

/**
 * One private rehearsal on a fixture provider: its lifecycle, its wire and what was observed.
 *
 * @param refusedStarts - How many first voice starts the server refuses, as the provider's refusal.
 * @param started - What the server adds to a voice start it accepts.
 */
async function stage(
  page: Page,
  mockApi: MockApi,
  current: TrainingAttempt,
  refusedStarts = 0,
  started: Partial<TrainingLiveStart> = {}
) {
  const workspace = theatreWorkspace(current);
  workspace.live = {
    ...workspace.live,
    available: true,
    provider: 'gemini',
    model: 'gemini-fixture-live',
    reason: null,
  };
  // The quarter opens the open session of the language it shows.
  const language = current.preparation.immersion?.language;
  if (language) workspace.active_attempts = { [language]: current.id };
  const seen = {
    starts: [] as string[],
    closes: [] as string[],
    ordinary: [] as string[],
    controls: [] as string[],
    observed: [] as TrainingLiveSegment[],
    connected: 0,
    refused: 0,
  };
  let session = '';
  // The provider's side of the current connection, once the browser opened it.
  const link: { socket: WebSocketRoute | null } = { socket: null };
  const receipt = (command: string): TrainingReceipt => ({
    command_id: command,
    resource_id: current.id,
    revision: current.revision,
    replayed: false,
    execution_id: null,
    checkpoint_id: null,
  });
  page.on('request', request => {
    if (/\/chat\/stream|\/live\/sessions/.test(request.url())) seen.ordinary.push(request.url());
  });
  await mockApi([
    idleNotificationStream,
    { url: '**/api/v1/live/config', json: trainingLiveConfig },
    {
      url: new RegExp('/api/v1/training/' + current.feature + '(?:\\?.*)?$'),
      handler: route => route.fulfill({ json: workspace }),
    },
    {
      url: `**/api/v1/training/attempts/${current.id}`,
      handler: route => route.fulfill({ json: current }),
    },
    {
      url: `**/api/v1/training/attempts/${current.id}/controls`,
      method: 'POST',
      handler: route => {
        const body: { command_id: string; action: string } = route.request().postDataJSON();
        seen.controls.push(body.action);
        expect(['start', 'resume']).toContain(body.action);
        current.phase = 'practising';
        current.started_at ??= new Date().toISOString();
        current.revision++;
        return route.fulfill({ json: receipt(body.command_id) });
      },
    },
    {
      url: `**/api/v1/training/attempts/${current.id}/live`,
      method: 'POST',
      handler: route => {
        const body: { command_id: string; revision: number } = route.request().postDataJSON();
        expect(body.revision).toBe(current.revision);
        session = body.command_id;
        if (seen.refused < refusedStarts) {
          // The API's coded refusal of a start (`domains/live/errors.py`): nothing opened.
          seen.refused++;
          return route.fulfill({
            status: 422,
            json: { detail: { code: 'provider_refused', message: 'The provider refused.' } },
          });
        }
        seen.starts.push(session);
        current.live_generation++;
        current.revision++;
        return route.fulfill({
          json: {
            ...trainingLiveStart(current.id, session, current.revision, current.live_generation),
            ...started,
          },
        });
      },
    },
    {
      url: /\/api\/v1\/training\/live\/[^/]+\/evidence$/,
      method: 'POST',
      handler: route => {
        const body: { command_id: string; generation: number; segments: TrainingLiveSegment[] } =
          route.request().postDataJSON();
        expect(body.generation).toBe(current.live_generation);
        seen.observed.push(...body.segments);
        current.evidence.push(
          ...body.segments.map(segment => ({
            id: segment.segment_id,
            sequence: current.evidence.length + segment.sequence,
            speaker: segment.speaker,
            text: segment.text,
            provenance: 'transcribed' as const,
            created_at: new Date().toISOString(),
            live: { ...segment, session_id: session, generation: body.generation },
          }))
        );
        current.revision++;
        return route.fulfill({ json: receipt(body.command_id) });
      },
    },
    {
      // What a start that failed left behind: its reservation, closed (the read the
      // browser recovers an uncertain opening with).
      url: /\/api\/v1\/training\/live\/[^/]+$/,
      method: 'GET',
      handler: route =>
        route.fulfill({
          json: {
            session_id: session,
            attempt_id: current.id,
            generation: current.live_generation,
            phase: 'closed',
            revoked: false,
            closed_at: new Date().toISOString(),
          } satisfies TrainingLiveStatus,
        }),
    },
    {
      url: /\/api\/v1\/training\/live\/[^/]+\/close$/,
      method: 'POST',
      handler: route => {
        const body: { action: string; transport_joined: boolean } = route.request().postDataJSON();
        expect(body.transport_joined).toBe(true);
        seen.closes.push(body.action);
        current.phase = body.action === 'pause' ? 'paused' : 'review';
        current.revision++;
        return route.fulfill({
          json: {
            session_id: session,
            attempt_id: current.id,
            generation: current.live_generation,
            phase: 'closed',
            revoked: false,
            closed_at: new Date().toISOString(),
          } satisfies TrainingLiveStatus,
        });
      },
    },
  ]);
  await page.routeWebSocket(/generativelanguage\.googleapis\.com/, socket => {
    link.socket = socket;
    socket.onMessage(message => {
      const value: { setup?: unknown } = JSON.parse(String(message));
      if (value.setup) {
        seen.connected++;
        socket.send(Buffer.from(JSON.stringify({ setupComplete: {} })));
      }
    });
  });
  const frame = (value: unknown) => link.socket?.send(Buffer.from(JSON.stringify(value)));
  return {
    seen,
    speak: () => {
      frame({
        usageMetadata: { promptTokenCount: 100, responseTokenCount: 20, totalTokenCount: 120 },
      });
      frame({
        serverContent: {
          inputTranscription: { text: 'I can help tomorrow.' },
          outputTranscription: { text: 'Let us agree on tomorrow.' },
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
    },
    /** The provider closes the connection: nobody asked for it. */
    drop: () => link.socket?.close({ code: 1011, reason: 'provider gone' }),
  };
}

test('private Live pauses, resumes with a fresh owner and sums its own consumption without chat', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = theatreAttempt({ modality: 'live' });
  const { seen, speak } = await stage(page, mockApi, current);
  await page.goto('/en/dashboard/theatre');
  // A rehearsal found already running connects nothing by itself: the act is the person's.
  await expect(
    page.getByRole('status').filter({ hasText: 'Microphone not connected' })
  ).toBeVisible();
  expect(seen.starts).toEqual([]);
  await page.getByRole('button', { name: 'Connect the microphone', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(1);
  speak();
  await expect.poll(() => seen.observed.length).toBeGreaterThanOrEqual(2);
  await expect(page.getByTestId('training-live-usage')).toContainText('120');
  await page.getByRole('button', { name: 'Pause', exact: true }).click();
  await expect.poll(() => seen.closes.length).toBe(1);
  await expect(page.getByRole('button', { name: 'Resume', exact: true })).toBeVisible();
  expect(seen.starts).toHaveLength(1);
  // Resuming is one gesture: the microphone connects with it, on a fresh owner.
  await page.getByRole('button', { name: 'Resume', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(2);
  await expect(
    page.getByRole('button', { name: 'Connect the microphone', exact: true })
  ).toHaveCount(0);
  speak();
  await expect(page.getByTestId('training-live-usage')).toContainText('240');
  await page.getByRole('button', { name: 'Stop and review', exact: true }).click();
  await expect.poll(() => seen.closes.length).toBe(2);
  expect(seen.closes).toEqual(['pause', 'stop']);
  expect(new Set(seen.starts).size).toBe(2);
  expect(seen.ordinary).toEqual([]);
  await expect(page.getByTestId('training-live-usage')).toContainText('240');
  expect(
    seen.observed.every(
      row => row.finality === 'provider_turn_complete' || row.finality === 'connection_end'
    )
  ).toBe(true);
});

test('a rejected final meter pauses the rehearsal with the saved amount and releases the microphone owner', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = theatreAttempt({ modality: 'live' });
  const { seen, speak } = await stage(page, mockApi, current);
  let meterRejected = false;
  const status = (phase: 'running' | 'closed'): TrainingLiveStatus => ({
    session_id: seen.starts[0],
    attempt_id: current.id,
    generation: current.live_generation,
    phase,
    revoked: phase === 'closed',
    closed_at: phase === 'closed' ? new Date().toISOString() : null,
  });
  await page.route(/\/api\/v1\/training\/live\/[^/]+$/, route =>
    route.fulfill({ json: status('running') })
  );
  await page.route(/\/api\/v1\/training\/live\/[^/]+\/close$/, route => {
    const body: { action: string; usage: { text_in: number } | null } = route
      .request()
      .postDataJSON();
    expect(body.action).toBe('pause');
    if (body.usage !== null) {
      expect(meterRejected).toBe(false);
      meterRejected = true;
      return route.fulfill({
        status: 422,
        json: { detail: { error_code: 'training_live_usage_invalid' } },
      });
    }
    expect(meterRejected).toBe(true);
    current.phase = 'paused';
    current.revision++;
    return route.fulfill({
      json: {
        ...status('closed'),
        personal_usage: {
          session_id: seen.starts[0],
          provider: 'gemini',
          tokens: 19,
          cost_eur: '0.0002',
          seconds: 7,
          finalized: true,
        },
      } satisfies TrainingLiveStatus,
    });
  });
  await page.goto('/en/dashboard/theatre');
  await page.getByRole('button', { name: 'Connect the microphone', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(1);
  speak();
  const meter = page.getByTestId('training-live-usage');
  await expect(meter).toContainText('120');
  await page.getByRole('button', { name: 'Pause', exact: true }).click();
  await expect(meter).toContainText('19');
  await expect(meter).not.toContainText('120');
  await page.getByRole('button', { name: 'Resume', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(2);
});

test('starting a voice rehearsal connects its microphone in one gesture, and a connection the provider closes pauses it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = theatreAttempt({ modality: 'live', phase: 'preparing', started_at: null });
  const { seen, speak, drop } = await stage(page, mockApi, current);
  await page.goto('/en/dashboard/theatre');

  // One gesture: no second step asks for the microphone, and nothing explains one.
  await page.getByRole('button', { name: 'Start rehearsal', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(1);
  expect(seen.controls).toEqual(['start']);
  expect(seen.starts).toHaveLength(1);
  await expect(
    page.getByRole('status').filter({ hasText: 'Live rehearsal in progress' })
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Connect the microphone', exact: true })
  ).toHaveCount(0);
  await expect(page.getByText(/private fictional conversation/i)).toHaveCount(0);
  speak();
  await expect.poll(() => seen.observed.length).toBeGreaterThanOrEqual(2);

  // The provider closes the connection: the rehearsal is paused, never finished,
  // and the panel says what happened with the way back.
  drop();
  await expect.poll(() => seen.closes).toEqual(['pause']);
  await expect(
    page.getByRole('status').filter({
      hasText: 'The voice connection was interrupted. Resuming the rehearsal opens it again.',
    })
  ).toBeVisible();
  await page.getByRole('button', { name: 'Resume', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(2);
  expect(seen.controls).toEqual(['start', 'resume']);
  expect(seen.ordinary).toEqual([]);
});

test('a voice start the provider refuses says why, and the next gesture connects', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = theatreAttempt({ modality: 'live' });
  const { seen } = await stage(page, mockApi, current, 1);
  await page.goto('/en/dashboard/theatre');
  await page.getByRole('button', { name: 'Connect the microphone', exact: true }).click();

  // Production 2026-11-18: the panel said « Connection closed » and nothing else.
  await expect(page.getByRole('alert').filter({ hasText: 'The provider refused' })).toHaveText(
    'The provider refused the configured model. Check the connector settings.'
  );
  await expect(
    page.getByRole('status').filter({ hasText: 'Connection closed. Nothing reconnects' })
  ).toBeVisible();
  expect(seen.refused).toBe(1);
  expect(seen.starts).toEqual([]);
  expect(seen.connected).toBe(0);
  // Nothing was opened, so nothing is closed in its name, and the rehearsal still runs.
  expect(seen.closes).toEqual([]);

  // The refusal is not the rehearsal's end: the same control opens the microphone.
  await page.getByRole('button', { name: 'Connect the microphone', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(1);
  await expect(
    page.getByRole('status').filter({ hasText: 'Live rehearsal in progress' })
  ).toBeVisible();
  // A reason that no longer holds is no longer said.
  await expect(page.getByRole('alert').filter({ hasText: 'The provider refused' })).toHaveCount(0);
  expect(seen.ordinary).toEqual([]);
});

test('Language Live opens only on a gesture, reports the heard words and joins before review', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = languageAttempt({
    modality: 'live',
    phase: 'practising',
    started_at: new Date().toISOString(),
    expires_at: null,
    card: COFFEE_CARD,
  });
  await mockApi(languageStoreRoutes({ learners: [learner()] }));
  const { seen, speak } = await stage(page, mockApi, current);
  await page.goto('/en/dashboard/language');
  const connect = page.getByRole('button', { name: 'Connect the microphone', exact: true });
  await expect(connect).toBeVisible();
  expect(seen.starts).toEqual([]);
  await connect.click();
  await expect.poll(() => seen.connected).toBe(1);
  // A voice of the practised language is nothing to announce.
  await expect(page.getByText(en.languageQuarter.liveVoiceNotNative)).toHaveCount(0);
  speak();
  await expect.poll(() => seen.observed.length).toBeGreaterThanOrEqual(2);
  const controls = en.languageQuarter.controls;
  await page.getByRole('button', { name: controls.pause, exact: true }).click();
  await expect.poll(() => seen.closes).toEqual(['pause']);
  await page.getByRole('button', { name: controls.resume, exact: true }).click();
  await expect.poll(() => seen.connected).toBe(2);
  // The quarter speaks of a conversation: it ends, then its debrief can be asked for.
  await page.getByRole('button', { name: controls.stop, exact: true }).click();
  await expect.poll(() => seen.closes).toEqual(['pause', 'stop']);
  await expect(
    page.getByRole('heading', { name: en.languageQuarter.debrief.title, exact: true })
  ).toBeVisible();
  expect(new Set(seen.starts).size).toBe(2);
  expect(seen.ordinary).toEqual([]);
});

test('Language Live says when the provider has no voice of the practised language', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = languageAttempt({
    modality: 'live',
    phase: 'practising',
    started_at: new Date().toISOString(),
    expires_at: null,
    card: COFFEE_CARD,
  });
  await mockApi(languageStoreRoutes({ learners: [learner()] }));
  const { seen } = await stage(page, mockApi, current, 0, { partner_voice_native: false });
  await page.goto('/en/dashboard/language');
  const notice = page.getByRole('note').filter({ hasText: en.languageQuarter.liveVoiceNotNative });
  // Nothing is said of a voice before a connection exists.
  await expect(notice).toHaveCount(0);
  await page.getByRole('button', { name: 'Connect the microphone', exact: true }).click();
  await expect.poll(() => seen.connected).toBe(1);
  await expect(notice).toBeVisible();
  // The conversation runs all the same: the notice refuses nothing.
  await expect(
    page.getByRole('button', { name: en.languageQuarter.controls.pause, exact: true })
  ).toBeEnabled();
});
