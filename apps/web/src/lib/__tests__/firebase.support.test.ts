import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { MessagePayload } from 'firebase/messaging';

const sdk = vi.hoisted(() => ({
  support: vi.fn<() => Promise<boolean>>(),
  messaging: vi.fn(() => ({})),
  token: vi.fn(async () => 'device-token'),
  unsubscribe: vi.fn(),
  receive: undefined as ((payload: MessagePayload) => void) | undefined,
  listen: vi.fn((_instance: unknown, receive: (payload: MessagePayload) => void) => {
    sdk.receive = receive;
    return sdk.unsubscribe;
  }),
}));
vi.mock('firebase/app', () => ({
  initializeApp: vi.fn(() => ({})),
  getApps: vi.fn(() => []),
  getApp: vi.fn(() => ({})),
}));
vi.mock('firebase/messaging', () => ({
  isSupported: sdk.support,
  getMessaging: sdk.messaging,
  getToken: sdk.token,
  onMessage: sdk.listen,
}));
beforeEach(() => {
  vi.resetModules();
  vi.clearAllMocks();
  sdk.receive = undefined;
  sdk.support.mockResolvedValue(true);
  for (const name of ['API_KEY', 'PROJECT_ID', 'MESSAGING_SENDER_ID', 'VAPID_KEY'])
    vi.stubEnv(`NEXT_PUBLIC_FIREBASE_${name}`, 'test');
  vi.stubGlobal('Notification', {
    permission: 'granted',
    requestPermission: vi.fn(async () => 'granted'),
  });
  vi.stubGlobal('navigator', {
    serviceWorker: {
      register: vi.fn(async () => ({ scope: '/' })),
      ready: Promise.resolve({}),
      getRegistration: vi.fn(async () => ({ scope: '/' })),
    },
  });
  for (const method of ['log', 'info', 'warn', 'error'] as const)
    vi.spyOn(console, method).mockImplementation(() => {});
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

it.each(['unsupported', 'rejected'] as const)(
  'does not initialise messaging when the support probe is %s',
  async mode => {
    if (mode === 'unsupported') sdk.support.mockResolvedValue(false);
    else sdk.support.mockRejectedValue(new Error('private reason'));
    const { onForegroundMessage, getExistingFcmToken } = await import('../firebase');
    const stop = onForegroundMessage(vi.fn());
    await expect(getExistingFcmToken()).resolves.toBeNull();
    await vi.waitFor(() => expect(sdk.support).toHaveBeenCalled());
    expect(sdk.messaging).not.toHaveBeenCalled();
    expect(sdk.listen).not.toHaveBeenCalled();
    expect(JSON.stringify(vi.mocked(console.error).mock.calls)).not.toContain('private reason');
    stop?.();
  }
);
it('does not attach a foreground listener after its owner unsubscribes during the probe', async () => {
  let resolveProbe: (supported: boolean) => void = () => {};
  sdk.support.mockImplementation(
    () =>
      new Promise(resolve => {
        resolveProbe = resolve;
      })
  );
  const { onForegroundMessage } = await import('../firebase');
  const stop = onForegroundMessage(vi.fn());
  stop?.();
  resolveProbe(true);
  await vi.waitFor(() => expect(sdk.messaging).toHaveBeenCalled());
  expect(sdk.listen).not.toHaveBeenCalled();
});
it('shares initialization, delivers messages, retrieves tokens and detaches once', async () => {
  const { onForegroundMessage, getExistingFcmToken } = await import('../firebase');
  const receive = vi.fn();
  const stop = onForegroundMessage(receive);
  await expect(getExistingFcmToken()).resolves.toBe('device-token');
  await vi.waitFor(() => expect(sdk.listen).toHaveBeenCalledOnce());
  const payload = {
    from: 'unit-sender',
    collapseKey: 'test',
    messageId: 'sample',
  } satisfies MessagePayload;
  sdk.receive?.(payload);
  expect(receive).toHaveBeenCalledWith(payload);
  expect(sdk.support).toHaveBeenCalledOnce();
  expect(sdk.messaging).toHaveBeenCalledOnce();
  stop?.();
  stop?.();
  sdk.receive?.(payload);
  expect(receive).toHaveBeenCalledOnce();
  expect(sdk.unsubscribe).toHaveBeenCalledOnce();
});
