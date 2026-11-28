/**
 * The SMS acts claim once (spec 2026-11-18, § 5.4): two calls in the same tick — a double
 * click before React draws again — reach the server once, because the guard is a ref, not
 * state; and every act publishes the `sms` resource, so the pages re-read in place.
 */
import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { SmsSendRequest, SmsSendResult, SmsSendingStatus } from '@/types/sms';

const { get, post, publish } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  publish: vi.fn(),
}));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const real = await importOriginal<typeof import('@/lib/api-client')>();
  const client = { get, post };
  return { ...real, default: client, apiClient: client };
});
vi.mock('@/lib/application-resources', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/application-resources')>()),
  publishApplicationResources: publish,
}));
import { useSmsSend } from '../useSmsSend';
import { useSmsSending } from '../useSmsSending';

function sendingStatus(overrides: Partial<SmsSendingStatus> = {}): SmsSendingStatus {
  return {
    offered: true,
    enabled: false,
    assistant_reads: true,
    connector: 'ready',
    provider: 'google',
    address: 'me@example.com',
    destination: 'me@example.com',
    destination_custom: false,
    destination_pending: null,
    destination_pending_until: null,
    destination_code_length: 6,
    destination_changed: false,
    has_code: false,
    sent_today: 0,
    failed_today: 0,
    uncertain_today: 0,
    region: 'FR',
    max_recipients: 10,
    max_body_chars: 1000,
    recipient_query_min_chars: 2,
    ...overrides,
  };
}

const request: SmsSendRequest = {
  recipients: ['+33612345678'],
  body: 'Coucou',
  idempotency_key: '00000000-0000-4000-8000-000000000001',
};

beforeEach(() => {
  vi.clearAllMocks();
  get.mockResolvedValue(sendingStatus());
});

it('sends one submission for two calls in the same tick, then publishes the SMS', async () => {
  const answer = Promise.withResolvers<SmsSendResult>();
  post.mockReturnValueOnce(answer.promise);
  const { result } = renderHook(() => useSmsSend());
  let second: Promise<SmsSendResult | undefined> | undefined;
  act(() => {
    void result.current.send(request);
    second = result.current.send(request);
  });
  await expect(second).resolves.toBeUndefined();
  await act(async () => answer.resolve({ submission_id: 's', outcomes: [] }));
  expect(post).toHaveBeenCalledTimes(1);
  expect(publish).toHaveBeenCalledWith('owner', new Set(['sms']));
});

it('claims one activation for two calls in the same tick', async () => {
  const answer = Promise.withResolvers<SmsSendingStatus>();
  post.mockReturnValueOnce(answer.promise);
  const { result } = renderHook(() => useSmsSending());
  await waitFor(() => expect(get).toHaveBeenCalled());
  let second: Promise<SmsSendingStatus | undefined> | undefined;
  act(() => {
    void result.current.activate();
    second = result.current.activate();
  });
  await expect(second).resolves.toBeUndefined();
  await act(async () => answer.resolve(sendingStatus({ enabled: true, has_code: true })));
  expect(post).toHaveBeenCalledTimes(1);
  expect(post.mock.calls[0][0]).toBe('/sms/sending/activate');
});
