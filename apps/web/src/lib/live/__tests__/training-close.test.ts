import { afterEach, expect, it, vi } from 'vitest';
import { trainingLiveStart } from '../../../../e2e/fixtures/training-live';
import apiClient from '@/lib/api-client';
import type { TrainingLiveStatus } from '@/types/training';
import { EMPTY_METER } from '../meter';
import { TrainingVoiceSession } from '../training-session';

afterEach(() => vi.unstubAllGlobals());

const refused = () =>
  Response.json({ detail: { error_code: 'training_live_usage_invalid' } }, { status: 422 });

async function open(provider: 'gemini' | 'elevenlabs' = 'gemini') {
  const wire = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', wire);
  wire.mockImplementationOnce(async (_url, init) => {
    const { command_id }: { command_id: string } = JSON.parse(String(init?.body));
    const connection = trainingLiveStart('attempt', command_id, 2, 3);
    if (provider === 'elevenlabs') {
      connection.provider = provider;
      connection.rates = null;
      connection.capabilities.vendor_billed = true;
    }
    return Response.json(connection);
  });
  const onUsage = vi.fn();
  const onSettled = vi.fn();
  const session = new TrainingVoiceSession({
    attemptId: 'attempt',
    revision: 1,
    isCurrent: () => true,
    onState: vi.fn(),
    onAcknowledged: vi.fn(),
    onEvidenceFailure: vi.fn(),
    onSettled,
    onUsage,
  });
  const connection = await session.open(apiClient);
  wire.mockClear();
  const running: TrainingLiveStatus = {
    session_id: connection.session_id,
    attempt_id: connection.attempt_id,
    generation: connection.generation,
    phase: 'running',
    revoked: false,
    closed_at: null,
  };
  const closed: TrainingLiveStatus = {
    ...running,
    phase: 'closed',
    revoked: true,
    closed_at: new Date().toISOString(),
    personal_usage: {
      session_id: connection.session_id,
      provider: connection.provider,
      finalized: true,
      tokens: 19,
      cost_eur: '0.0002',
      seconds: 7,
    },
  };
  const observation = {
    meter: { ...EMPTY_METER, reports: 1, textIn: 40 },
    rates: connection.rates,
    seconds: 12,
    conversationId: 'vendor-conversation',
  };
  const closes = (): Record<string, unknown>[] =>
    wire.mock.calls
      .filter(([url]) => String(url).endsWith('/close'))
      .map(([, init]) => JSON.parse(String(init?.body)));
  return { session, wire, onSettled, onUsage, running, closed, observation, closes };
}

it.each([
  ['pause', refused],
  [
    'stop',
    () =>
      Response.json(
        {
          detail: [{ loc: ['body', 'usage', 'seconds'], type: 'finite_number' }],
        },
        { status: 422 }
      ),
  ],
] as const)(
  'settles %s with the last accepted usage and keeps the close identity',
  async (action, rejection) => {
    const { session, wire, onSettled, onUsage, running, closed, observation, closes } =
      await open();
    wire
      .mockResolvedValueOnce(rejection())
      .mockResolvedValueOnce(Response.json(running))
      .mockResolvedValueOnce(Response.json(closed));
    await session.close(action, observation);
    expect(session.settled).toBe(true);
    expect(onSettled).toHaveBeenCalledOnce();
    expect(onUsage).toHaveBeenCalledWith(
      expect.objectContaining({ tokens: 19, euros: 0.0002, seconds: 7 })
    );
    const [original, retry] = closes();
    expect(closes()).toHaveLength(2);
    expect(original).toMatchObject({
      generation: 3,
      action,
      transport_joined: true,
      provider_conversation_id: 'vendor-conversation',
      usage: { text_in: 40 },
    });
    expect(retry).toEqual({ ...original, usage: null });
  }
);

it('releases an already closed session without replay or publishing an unaccepted meter', async () => {
  const { session, wire, onSettled, onUsage, closed, observation, closes } = await open();
  wire
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(Response.json({ ...closed, personal_usage: null }));
  await session.close('stop', observation);
  expect(onSettled).toHaveBeenCalledOnce();
  expect(closes()).toHaveLength(1);
  expect(onUsage).not.toHaveBeenCalled();
});

it('recovers a lost answer to the bare close without resending the refused observation', async () => {
  const { session, wire, onSettled, onUsage, running, closed, observation, closes } = await open();
  wire
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(Response.json(running))
    .mockRejectedValueOnce(new TypeError('connection lost'));
  await session.close('pause', observation);
  expect(session.settled).toBe(false);
  expect(onUsage).not.toHaveBeenCalled();
  wire.mockResolvedValueOnce(Response.json(running)).mockResolvedValueOnce(Response.json(closed));
  await session.recover();
  expect(onSettled).toHaveBeenCalledOnce();
  const [original, bare, replay] = closes();
  expect(bare).toEqual({ ...original, usage: null });
  expect(replay).toEqual(bare);
});

it.each(['recover', 'close'] as const)(
  'can settle through %s after the status read was unavailable',
  async retry => {
    const { session, wire, onUsage, onSettled, closed, observation, closes } = await open();
    wire.mockResolvedValueOnce(Response.json(closed.personal_usage));
    await session.reportUsage({
      ...observation,
      meter: { ...EMPTY_METER, reports: 1, textIn: 19 },
      seconds: 7,
    });
    wire
      .mockResolvedValueOnce(refused())
      .mockRejectedValueOnce(new TypeError('status unavailable'));
    await session.close('stop', observation);
    expect(onSettled).not.toHaveBeenCalled();
    expect(onUsage).not.toHaveBeenCalled();
    const callsAfterJoin = wire.mock.calls.length;
    await session.reportUsage(observation);
    expect(wire).toHaveBeenCalledTimes(callsAfterJoin);
    wire.mockResolvedValueOnce(Response.json(closed));
    if (retry === 'recover') await session.recover();
    else await session.close('stop', observation);
    expect(closes()).toHaveLength(1);
    expect(onUsage).toHaveBeenCalledWith(expect.objectContaining({ tokens: 19, seconds: 7 }));
    expect(onSettled).toHaveBeenCalledOnce();
  }
);

it('leaves a refused bare close uncertain and performs no automatic third close', async () => {
  const { session, wire, onSettled, running, observation, closes } = await open();
  wire
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(Response.json(running))
    .mockResolvedValueOnce(refused());
  await session.close('pause', observation);
  expect(closes()).toHaveLength(2);
  expect(onSettled).not.toHaveBeenCalled();
  expect(session.settled).toBe(false);
});

it('shares the pending close with recovery when the owner leaves during a refusal', async () => {
  const { session, wire, onSettled, running, closed, observation, closes } = await open();
  const refusal = Promise.withResolvers<void>();
  wire.mockImplementation(async (url, init) => {
    if (!String(url).endsWith('/close')) return Response.json(running);
    const body: { usage: unknown } = JSON.parse(String(init?.body));
    if (body.usage === null) return Response.json(closed);
    await refusal.promise;
    return refused();
  });
  const closing = session.close('stop', observation);
  await vi.waitFor(() => expect(closes()).toHaveLength(1));
  const recovering = session.recover();
  refusal.resolve();
  await Promise.all([closing, recovering]);
  expect(session.settled).toBe(true);
  expect(onSettled).toHaveBeenCalledOnce();
  expect(closes()).toHaveLength(2);
  expect(closes()[1]).toEqual({ ...closes()[0], usage: null });
});

it('preserves the vendor-confirmed bill when the server saved no browser counters', async () => {
  const { session, wire, onUsage, running, closed, observation } = await open('elevenlabs');
  wire
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(Response.json(running))
    .mockResolvedValueOnce(
      Response.json({
        ...closed,
        personal_usage: null,
        vendor_bill: {
          provider: 'elevenlabs',
          cost_usd: 2,
          duration_seconds: 9,
          credits: null,
          llm_credits: null,
          llm_tokens: null,
          llm_cost_usd: null,
          call_credits: null,
          platform_credits: null,
          llm_model: null,
          tts_model: null,
        },
      } satisfies TrainingLiveStatus)
    );
  await session.close('stop', observation);
  expect(onUsage).toHaveBeenCalledWith(
    expect.objectContaining({ tokens: null, euros: 1.8, seconds: 9 })
  );
});

it('joins the final evidence write before closing and never replays it to recover the meter', async () => {
  const { session, wire, onSettled, running, closed, observation } = await open();
  const evidence = Promise.withResolvers<Response>();
  wire
    .mockReturnValueOnce(evidence.promise)
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(Response.json(running))
    .mockResolvedValueOnce(Response.json(closed));
  session.transcript('assistant', 'One more sentence');
  session.audio();
  session.played();
  session.playbackDrained();
  const closing = session.close('pause', observation);
  await vi.waitFor(() => expect(wire).toHaveBeenCalledTimes(1));
  const recovering = session.recover();
  const [firstUrl, firstInit] = wire.mock.calls[0];
  expect(String(firstUrl)).toMatch(/\/evidence$/);
  expect(JSON.parse(String(firstInit?.body))).toMatchObject({
    segments: [
      {
        speaker: 'actor',
        text: 'One more sentence',
        playback: 'played',
        finality: 'connection_end',
      },
    ],
  });
  evidence.resolve(Response.json({ revision: 3 }));
  await Promise.all([closing, recovering]);
  expect(wire.mock.calls.map(([, init]) => init?.method)).toEqual(['POST', 'POST', 'GET', 'POST']);
  expect(onSettled).toHaveBeenCalledOnce();
});

it.each([
  new TypeError('connection lost'),
  Response.json({ detail: { error_code: 'training_revision_conflict' } }, { status: 409 }),
  Response.json({ detail: { error_code: 'training_live_usage_invalid' } }, { status: 503 }),
  Response.json({ detail: 'training_live_usage_invalid' }, { status: 422 }),
  Response.json(
    { detail: [{ loc: ['body', 'usage'] }, { loc: ['body', 'generation'] }] },
    { status: 422 }
  ),
  Response.json({ detail: [] }, { status: 422 }),
])('keeps the full command for an ambiguous or unrelated refusal (%#)', async error => {
  const { session, wire, observation, onUsage, running, closed, closes } = await open();
  if (error instanceof Error) wire.mockRejectedValueOnce(error);
  else wire.mockResolvedValueOnce(error);
  await session.close('stop', observation);
  expect(wire).toHaveBeenCalledTimes(1);
  expect(session.settled).toBe(false);
  expect(onUsage).not.toHaveBeenCalled();
  wire.mockResolvedValueOnce(Response.json(running)).mockResolvedValueOnce(Response.json(closed));
  await session.recover();
  expect(session.settled).toBe(true);
  const [original, replay] = closes();
  expect(original).toMatchObject({ usage: { text_in: 40 } });
  expect(replay).toEqual(original);
});
