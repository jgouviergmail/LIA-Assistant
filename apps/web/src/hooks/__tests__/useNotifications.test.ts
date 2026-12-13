/**
 * useNotifications — the SSE channel every proactive signal rides on.
 *
 * The `EventSource` is replaced by a controllable fake, so the properties that
 * only show up in the field are driven explicitly here:
 *
 *  - a dropped connection **reconnects with a growing delay** that stops
 *    growing at a ceiling — it is never given up on while the tab is looked
 *    at, pauses while it is hidden, and resumes at once back online; a
 *    reopened stream is announced, since what was published meanwhile is
 *    lost (ADR-320);
 *  - the thread's own sync signals reach their callback and never the
 *    notification list;
 *  - the same notification arriving twice (SSE retry, FCM duplicate) is
 *    counted once, and the backlog is capped;
 *  - logging out or unmounting closes the stream **and** cancels a pending
 *    reconnect — a timer that survives would reopen a stream for a user who
 *    is no longer there.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import { renderHook, act } from '@/__tests__/test-utils';
import type { MessagePayload } from 'firebase/messaging';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
const { onForegroundMessage } = vi.hoisted(() => ({
  onForegroundMessage: vi.fn<(callback: (payload: MessagePayload) => void) => () => void>(() =>
    vi.fn()
  ),
}));
vi.mock('@/lib/firebase', () => ({ onForegroundMessage }));
const { redirectToLogin } = vi.hoisted(() => ({ redirectToLogin: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  redirectToLogin,
}));

import {
  RECONNECT_DELAY_MS,
  RECONNECT_MAX_DELAY_MS,
  routeNotification,
  useNotifications,
} from '../useNotifications';
import type { Notification } from '@/hooks/useNotifications';
import { NEWS_SIGNAL_SPACING_MS } from '@/lib/constants';
import { logger } from '@/lib/logger';
import { useCompanionEnvironmentStore } from '@/stores/companionEnvironmentStore';
import { useMailAnalysisSignalStore } from '@/stores/mailAnalysisStore';

/** A controllable EventSource: the test decides when it opens, fails, emits. */
class FakeEventSource {
  static instances: FakeEventSource[] = [];

  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  readyState = 0;
  closed = false;
  private listeners = new Map<string, (event: MessageEvent) => void>();

  constructor(
    readonly url: string,
    readonly init?: { withCredentials?: boolean }
  ) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, handler: (event: MessageEvent) => void) {
    this.listeners.set(type, handler);
  }

  close() {
    this.closed = true;
    this.readyState = 2;
  }

  /** Delivers a payload on the named SSE event, as the backend does. */
  emit(data: unknown, type = 'notification') {
    const handler = type === 'message' ? this.onmessage : this.listeners.get(type);
    handler?.({ data: typeof data === 'string' ? data : JSON.stringify(data) } as MessageEvent);
  }

  fail() {
    this.onerror?.(new Event('error'));
  }
}

const live = () => FakeEventSource.instances[FakeEventSource.instances.length - 1];

function setup(over: Parameters<typeof useNotifications>[0] = {}) {
  return renderHook(() =>
    useNotifications({ isAuthenticated: true, enableSSE: true, enableFCM: false, ...over })
  );
}

/** Opens the stream and hands back the live fake. */
function connected(over: Parameters<typeof useNotifications>[0] = {}) {
  const hook = setup(over);
  act(() => live().onopen?.());
  return { ...hook, source: live() };
}

beforeEach(() => {
  vi.clearAllMocks();
  FakeEventSource.instances = [];
  vi.stubGlobal('EventSource', FakeEventSource);
});

function setVisibility(state: DocumentVisibilityState) {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => state });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  setVisibility('visible');
});

describe('useNotifications — connection lifecycle', () => {
  it('opens an authenticated stream on the notifications endpoint', () => {
    const { result } = connected();

    expect(live().url).toMatch(/\/api\/v1\/notifications\/stream$/);
    expect(live().init?.withCredentials).toBe(true);
    expect(result.current.isConnected).toBe(true);
    expect(result.current.error).toBeNull();
  });

  it('stays offline while the user is not authenticated', () => {
    const { result } = setup({ isAuthenticated: false });

    expect(FakeEventSource.instances).toHaveLength(0);
    expect(result.current.isConnected).toBe(false);
  });

  it('stays offline when the channel is disabled', () => {
    setup({ enableSSE: false });

    expect(FakeEventSource.instances).toHaveLength(0);
  });

  it('closes the stream when the user logs out', () => {
    const { rerender } = renderHook(
      ({ isAuthenticated }) =>
        useNotifications({ isAuthenticated, enableSSE: true, enableFCM: false }),
      { initialProps: { isAuthenticated: true } }
    );
    const source = live();

    rerender({ isAuthenticated: false });

    expect(source.closed).toBe(true);
  });

  it('closes the stream on unmount', () => {
    const { unmount } = connected();
    const source = live();

    unmount();

    expect(source.closed).toBe(true);
  });
});

describe('useNotifications — reconnection', () => {
  beforeEach(() => vi.useFakeTimers());

  it('reopens the stream after a growing delay', () => {
    const { result } = connected();

    act(() => live().fail());
    expect(result.current.isConnected).toBe(false);
    expect(FakeEventSource.instances).toHaveLength(1);

    // First attempt after one delay unit.
    act(() => void vi.advanceTimersByTime(3_000));
    expect(FakeEventSource.instances).toHaveLength(2);

    // The second retry waits longer than the first: 2 × 3 s.
    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(3_000));
    expect(FakeEventSource.instances).toHaveLength(2);
    act(() => void vi.advanceTimersByTime(3_000));
    expect(FakeEventSource.instances).toHaveLength(3);
  });

  it('never gives up while the tab is looked at — the delay stops growing instead', () => {
    // Five failures used to end the channel until a manual reload (ADR-320).
    const { result } = connected();

    for (let attempt = 1; attempt <= 30; attempt++) {
      act(() => live().fail());
      act(() => void vi.advanceTimersByTime(RECONNECT_MAX_DELAY_MS));
    }
    expect(FakeEventSource.instances).toHaveLength(31);
    expect(result.current.error).toBeNull();

    // Past the ceiling, one more minute is the longest any retry waits.
    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(RECONNECT_MAX_DELAY_MS - 1));
    expect(FakeEventSource.instances).toHaveLength(31);
    act(() => void vi.advanceTimersByTime(1));
    expect(FakeEventSource.instances).toHaveLength(32);
  });

  it('does not retry for a hidden tab, and reconnects when it is looked at again', () => {
    connected();
    setVisibility('hidden');

    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(10 * 60_000));
    expect(FakeEventSource.instances).toHaveLength(1);

    setVisibility('visible');
    act(() => void document.dispatchEvent(new Event('visibilitychange')));
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it('reconnects at once when the device is back online', () => {
    connected();

    act(() => live().fail());
    act(() => void window.dispatchEvent(new Event('online')));

    // No backoff computed while the network was down is waited for.
    expect(FakeEventSource.instances).toHaveLength(2);
    act(() => void vi.advanceTimersByTime(RECONNECT_DELAY_MS));
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it('announces a stream that is open again after a drop — not the first open', () => {
    const onReconnected = vi.fn();
    connected({ onReconnected });
    expect(onReconnected).not.toHaveBeenCalled();

    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(RECONNECT_DELAY_MS));
    act(() => live().onopen?.());

    expect(onReconnected).toHaveBeenCalledTimes(1);
  });

  it('resets the attempt budget once a connection succeeds again', () => {
    connected();

    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(3_000));
    act(() => live().onopen?.());

    // Back to a first-attempt delay, not the escalated one.
    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(3_000));
    expect(FakeEventSource.instances).toHaveLength(3);
  });

  it('cancels a pending reconnect when the user leaves', () => {
    const { unmount } = connected();

    act(() => live().fail());
    unmount();
    act(() => void vi.advanceTimersByTime(60_000));

    // A surviving timer would open a stream for a user who is gone.
    expect(FakeEventSource.instances).toHaveLength(1);
  });
});

describe('useNotifications — eviction (superseded)', () => {
  // The backend caps concurrent streams per user (newest wins) and tells an
  // evicted stream so with an `superseded` SSE event before closing it.
  // Eviction is a deliberate verdict, not a failure: no retry budget burned,
  // no user-facing error — and only a VISIBLE tab retakes a slot immediately.

  it('reconnects immediately when the tab is visible', () => {
    const { result, source } = connected();

    act(() => source.emit({ reason: 'newer_stream' }, 'superseded'));

    expect(source.closed).toBe(true);
    expect(result.current.error).toBeNull();
    // A visible tab is in active use: it retakes a slot right away
    // (evicting, in turn, some hidden tab's stream server-side).
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it('waits for visibility before reconnecting when the tab is hidden', () => {
    const { result, source } = connected();
    setVisibility('hidden');

    act(() => source.emit({ reason: 'newer_stream' }, 'superseded'));

    expect(source.closed).toBe(true);
    expect(result.current.error).toBeNull();
    expect(FakeEventSource.instances).toHaveLength(1);

    // The user comes back to this tab: it resumes and takes a slot again.
    setVisibility('visible');
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it('does not resume after unmount even if the tab becomes visible', () => {
    const { source, unmount } = connected();
    setVisibility('hidden');
    act(() => source.emit({ reason: 'newer_stream' }, 'superseded'));
    unmount();

    setVisibility('visible');
    act(() => document.dispatchEvent(new Event('visibilitychange')));

    // A surviving listener would open a stream for a user who is gone.
    expect(FakeEventSource.instances).toHaveLength(1);
  });
});

describe('useNotifications — a revoked session', () => {
  // « Sign out this device » closes the stream server-side with
  // `session_revoked` (point 22). Retrying would only meet a 401 at every
  // backoff step: the stream closes for good and the page goes to the login.

  it('closes for good and sends the page to the login', () => {
    vi.useFakeTimers();
    const { result, source } = connected();

    act(() => source.emit({ reason: 'session_revoked' }, 'session_revoked'));
    act(() => vi.advanceTimersByTime(RECONNECT_MAX_DELAY_MS * 2));

    expect(source.closed).toBe(true);
    expect(FakeEventSource.instances).toHaveLength(1);
    expect(result.current.isConnected).toBe(false);
    expect(redirectToLogin).toHaveBeenCalledTimes(1);
  });

  it('does not reopen a revoked session when the network returns before navigation', () => {
    const { source } = connected();

    act(() => source.emit({ reason: 'session_revoked' }, 'session_revoked'));
    act(() => window.dispatchEvent(new Event('online')));

    expect(FakeEventSource.instances).toHaveLength(1);
    expect(redirectToLogin).toHaveBeenCalledTimes(1);
  });

  it('ignores a queued verdict from a stream that was already replaced', () => {
    const { source } = connected();
    act(() => source.emit({ reason: 'newer_stream' }, 'superseded'));
    const replacement = live();

    act(() => source.emit({ reason: 'session_revoked' }, 'session_revoked'));
    act(() => replacement.onopen?.());

    expect(redirectToLogin).not.toHaveBeenCalled();
    expect(replacement.closed).toBe(false);
  });
});

describe('useNotifications — the thread sync signals (ADR-320)', () => {
  it('hands them to their callback, never to the notification list', () => {
    const onConversationEvent = vi.fn();
    const onNotification = vi.fn();
    const { result } = connected({ onConversationEvent, onNotification });

    act(() => live().emit({ type: 'conversation_updated', conversation_id: 'c1' }));
    act(() => live().emit({ type: 'conversation_reset', conversation_id: 'c1' }));

    expect(onConversationEvent.mock.calls).toEqual([
      [{ type: 'conversation_updated', conversation_id: 'c1' }],
      [{ type: 'conversation_reset', conversation_id: 'c1' }],
    ]);
    expect(onNotification).not.toHaveBeenCalled();
    expect(result.current.notifications).toHaveLength(0);
    expect(result.current.unreadCount).toBe(0);
  });
});

describe('useNotifications — the companion weather (ADR-294, 2026-11-13)', () => {
  it('asks the companion to read its weather again, and is no notification', () => {
    const onNotification = vi.fn();
    const before = useCompanionEnvironmentStore.getState().refreshRequests;
    const { result } = connected({ onNotification });

    act(() => live().emit({ type: 'companion_weather' }));

    expect(useCompanionEnvironmentStore.getState().refreshRequests).toBe(before + 1);
    expect(onNotification).not.toHaveBeenCalled();
    expect(result.current.notifications).toHaveLength(0);
    // Read as a notice, the signal would be reported as a malformed message each time.
    expect(logger.warn).not.toHaveBeenCalled();
  });

  it('asks again when a dropped stream is open again: what was said meanwhile is lost', () => {
    vi.useFakeTimers();
    connected();
    const before = useCompanionEnvironmentStore.getState().refreshRequests;

    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(RECONNECT_DELAY_MS));
    act(() => live().onopen?.());

    expect(useCompanionEnvironmentStore.getState().refreshRequests).toBe(before + 1);
  });
});

describe('useNotifications — the inbox analysis panel (ADR-320)', () => {
  it('asks the panel to read itself again, and is no notification', () => {
    const onNotification = vi.fn();
    const before = useMailAnalysisSignalStore.getState().refreshRequests;
    const { result } = connected({ onNotification });

    act(() => live().emit({ type: 'mail_analysis' }));

    expect(useMailAnalysisSignalStore.getState().refreshRequests).toBe(before + 1);
    expect(onNotification).not.toHaveBeenCalled();
    expect(result.current.notifications).toHaveLength(0);
    expect(logger.warn).not.toHaveBeenCalled();
  });

  it('asks again when a dropped stream is open again: a change said meanwhile was lost', () => {
    vi.useFakeTimers();
    connected();
    const before = useMailAnalysisSignalStore.getState().refreshRequests;

    act(() => live().fail());
    act(() => void vi.advanceTimersByTime(RECONNECT_DELAY_MS));
    act(() => live().onopen?.());

    expect(useMailAnalysisSignalStore.getState().refreshRequests).toBe(before + 1);
  });
});

describe('useNotifications — incoming notifications', () => {
  it('keeps the newest first and counts it as unread', () => {
    const { result } = connected();

    act(() => live().emit({ type: 'reminder', reminder_id: 'r1', content: 'Appeler Marie' }));
    act(() => live().emit({ type: 'system', content: 'Maintenance' }));

    expect(result.current.notifications[0].content).toBe('Maintenance');
    expect(result.current.unreadCount).toBe(2);
  });

  it('ignores a duplicate id (an SSE retry must not double the badge)', () => {
    const { result } = connected();
    const payload = { type: 'reminder', reminder_id: 'r1', content: 'Appeler Marie' };

    act(() => live().emit(payload));
    act(() => live().emit(payload));

    expect(result.current.notifications).toHaveLength(1);
  });

  it('caps the backlog at fifty', () => {
    const { result } = connected();

    act(() => {
      for (let i = 0; i < 60; i++) {
        live().emit({ type: 'system', target_id: `n${i}`, content: `#${i}` });
      }
    });

    expect(result.current.notifications).toHaveLength(50);
    expect(result.current.notifications[0].content).toBe('#59');
  });

  it('accepts the default message event as well as the named one', () => {
    const { result } = connected();

    act(() => live().emit({ type: 'system', target_id: 'x', content: 'fallback' }, 'message'));

    expect(result.current.notifications).toHaveLength(1);
  });

  it('rebuilds the metadata a scheduled action sends flat', () => {
    const { result } = connected();

    act(() =>
      live().emit({
        type: 'scheduled_action',
        action_id: 'sa-1',
        title: 'Briefing',
        content: 'Terminé',
      })
    );

    expect(result.current.notifications[0]).toMatchObject({
      id: 'sa-1',
      metadata: { type: 'scheduled_action', action_id: 'sa-1', title: 'Briefing' },
    });
  });

  it('falls back through the id fields the backends use', () => {
    const { result } = connected();

    act(() =>
      live().emit({ type: 'oauth_health_critical', connector_id: 'c-9', content: 'Token' })
    );

    expect(result.current.notifications[0].id).toBe('c-9');
  });

  it('survives a payload it cannot parse', () => {
    const { result } = connected();

    act(() => live().emit('{not json'));

    expect(result.current.notifications).toHaveLength(0);
    expect(result.current.isConnected).toBe(true);
  });

  it('keeps malformed notification contents out of operational logs', () => {
    connected();
    const privateText = 'private-notification-canary@example.invalid';

    act(() => live().emit(`{"content":"${privateText}"`));

    expect(logger.warn).toHaveBeenCalled();
    expect(JSON.stringify(vi.mocked(logger.warn).mock.calls)).not.toContain(privateText);
  });

  it('hands every notification to the generic callback', () => {
    const onNotification = vi.fn();
    connected({ onNotification });

    act(() => live().emit({ type: 'system', target_id: 'x', content: 'hello' }));

    expect(onNotification).toHaveBeenCalledWith(expect.objectContaining({ content: 'hello' }));
  });
});

describe('useNotifications — reading state', () => {
  it('marks one notification as read', () => {
    const { result } = connected();
    act(() => live().emit({ type: 'reminder', reminder_id: 'r1', content: 'a' }));
    act(() => live().emit({ type: 'reminder', reminder_id: 'r2', content: 'b' }));

    act(() => result.current.markAsRead('r1'));

    expect(result.current.unreadCount).toBe(1);
    expect(result.current.notifications.find(n => n.id === 'r1')?.read).toBe(true);
  });

  it('marks everything as read', () => {
    const { result } = connected();
    act(() => live().emit({ type: 'reminder', reminder_id: 'r1', content: 'a' }));
    act(() => live().emit({ type: 'reminder', reminder_id: 'r2', content: 'b' }));

    act(() => result.current.markAllAsRead());

    expect(result.current.unreadCount).toBe(0);
  });

  it('clears the backlog', () => {
    const { result } = connected();
    act(() => live().emit({ type: 'reminder', reminder_id: 'r1', content: 'a' }));

    act(() => result.current.clearNotifications());

    expect(result.current.notifications).toEqual([]);
  });
});

describe('useNotifications — foreground push ownership', () => {
  it('does not subscribe to private pushes while unauthenticated', () => {
    setup({ isAuthenticated: false, enableFCM: true });

    expect(onForegroundMessage).not.toHaveBeenCalled();
  });

  it('clears private notifications and ignores queued pushes after logout', () => {
    const onNotification = vi.fn();
    const { result, rerender } = renderHook(
      ({ isAuthenticated }) =>
        useNotifications({ isAuthenticated, enableSSE: true, enableFCM: true, onNotification }),
      { initialProps: { isAuthenticated: true } }
    );
    const receivePush = onForegroundMessage.mock.calls[0][0];
    const unsubscribe = onForegroundMessage.mock.results[0].value;
    const payload = {
      from: 'unit-sender',
      collapseKey: 'reminders',
      messageId: 'private-reminder-fixture',
      data: { type: 'reminder', reminder_id: 'old-account', body: 'Private reminder' },
    } satisfies MessagePayload;
    act(() => receivePush(payload));
    expect(result.current.notifications).toHaveLength(1);

    rerender({ isAuthenticated: false });
    act(() => receivePush(payload));

    expect(unsubscribe).toHaveBeenCalledOnce();
    expect(result.current.notifications).toEqual([]);
    expect(onNotification).toHaveBeenCalledOnce();
  });
});

describe('routeNotification', () => {
  function notification(over: Partial<Notification> = {}): Notification {
    return {
      id: 'n1',
      type: 'system',
      content: 'hello',
      timestamp: new Date('2026-07-19T10:00:00Z'),
      read: false,
      ...over,
    };
  }

  it('routes the whole proactive family by prefix', () => {
    const onProactiveNotification = vi.fn();

    routeNotification(
      notification({ type: 'proactive_heartbeat', target_id: 't-1', metadata: { a: 1 } }),
      { onProactiveNotification }
    );

    expect(onProactiveNotification).toHaveBeenCalledWith('hello', 't-1', { a: 1 }, true);
  });

  it('ignores a proactive notification with no target', () => {
    const onProactiveNotification = vi.fn();

    routeNotification(notification({ type: 'proactive_interest' }), { onProactiveNotification });

    expect(onProactiveNotification).not.toHaveBeenCalled();
  });

  it('routes a reminder to its own handler', () => {
    const onReminder = vi.fn();
    const onProactiveNotification = vi.fn();

    routeNotification(notification({ type: 'reminder', reminder_id: 'r-1' }), {
      onReminder,
      onProactiveNotification,
    });

    expect(onReminder).toHaveBeenCalled();
    expect(onProactiveNotification).not.toHaveBeenCalled();
  });

  it('does nothing for a type nobody listens to', () => {
    const onReminder = vi.fn();

    expect(() => routeNotification(notification({ type: 'system' }), { onReminder })).not.toThrow();
    expect(onReminder).not.toHaveBeenCalled();
  });

  it.each(['__proto__', 'constructor', '__defineGetter__', 'toString'])(
    'ignores inherited object names received as a notification type: %s',
    type => {
      const onReminder = vi.fn();
      expect(() =>
        routeNotification(notification({ type: type as Notification['type'] }), { onReminder })
      ).not.toThrow();
      expect(onReminder).not.toHaveBeenCalled();
    }
  );
});

describe('SMS reception signals', () => {
  const owner = '11111111-1111-4111-8111-111111111111';
  const other = '22222222-2222-4222-8222-222222222222';
  const signal = {
    type: 'sms_received',
    user_id: owner,
    message_id: '33333333-3333-4333-8333-333333333333',
    occurrence_id: '44444444-4444-4444-8444-444444444444',
    url: '/en/dashboard/sms?message=33333333-3333-4333-8333-333333333333',
  };
  it('deduplicates SSE plus foreground FCM before callbacks and never adds a chat notification', () => {
    const onSmsReceived = vi.fn(),
      onNotification = vi.fn();
    const { source, result } = connected({
      ownerId: owner,
      enableFCM: true,
      onSmsReceived,
      onNotification,
    });
    const receive = onForegroundMessage.mock.calls.at(-1)?.[0];
    if (!receive) throw new Error('Missing foreground receiver');
    act(() => source.emit(signal));
    act(() => receive({ from: 'fixture', messageId: 'fixture', collapseKey: 'sms', data: signal }));
    expect(onSmsReceived).toHaveBeenCalledOnce();
    expect(result.current.notifications).toEqual([]);
    expect(onNotification).not.toHaveBeenCalled();
  });
  it('refuses a different owner and queued events after an account switch', () => {
    const onSmsReceived = vi.fn();
    const { rerender } = renderHook(
      ({ ownerId }) =>
        useNotifications({ isAuthenticated: true, ownerId, enableFCM: true, onSmsReceived }),
      { initialProps: { ownerId: owner } }
    );
    const old = live();
    const queued = onForegroundMessage.mock.calls.at(-1)?.[0];
    rerender({ ownerId: other });
    act(() => old.emit(signal));
    act(() =>
      queued?.({ from: 'fixture', messageId: 'fixture', collapseKey: 'sms', data: signal })
    );
    act(() => live().emit(signal));
    expect(onSmsReceived).not.toHaveBeenCalled();
    act(() => live().emit({ ...signal, user_id: other }));
    expect(onSmsReceived).toHaveBeenCalledOnce();
  });
  it('invalidates SMS reads after a dropped stream reopens, even without a replayed event', async () => {
    const { subscribeApplicationResource } = await import('@/lib/application-resources');
    const read = vi.fn();
    const unsubscribe = subscribeApplicationResource(owner, 'sms', read);
    vi.useFakeTimers();
    const { source } = connected({ ownerId: owner });
    expect(read).not.toHaveBeenCalled();
    act(() => source.fail());
    act(() => vi.advanceTimersByTime(RECONNECT_DELAY_MS));
    act(() => live().onopen?.());
    expect(read).toHaveBeenCalledOnce();
    unsubscribe();
  });
  it('routes owned News hints to rereads, never to notifications, and recovers after reconnect', async () => {
    const { subscribeApplicationResource } = await import('@/lib/application-resources');
    const read = vi.fn();
    const unsubscribe = subscribeApplicationResource(owner, 'news', read);
    vi.useFakeTimers();
    const { source, result } = connected({ ownerId: owner });
    const news = {
      type: 'news_changed',
      user_id: owner,
      signal_id: '33333333-3333-4333-8333-333333333333',
      observed_at: '2026-12-01T10:00:00Z',
    };
    act(() => source.emit({ ...news, user_id: other }));
    expect(read).not.toHaveBeenCalled();
    act(() => source.emit(news));
    act(() => source.emit(news));
    expect(read).toHaveBeenCalledOnce();
    expect(result.current.notifications).toEqual([]);
    act(() => source.fail());
    act(() => vi.advanceTimersByTime(RECONNECT_DELAY_MS));
    act(() => live().onopen?.());
    // The recovery is read once the spacing of the last read has passed, never lost.
    act(() => vi.advanceTimersByTime(NEWS_SIGNAL_SPACING_MS));
    expect(read).toHaveBeenCalledTimes(2);
    unsubscribe();
  });
  it('reads a burst of distinct News hints once now and once at the spacing’s end', async () => {
    const { subscribeApplicationResource } = await import('@/lib/application-resources');
    const read = vi.fn();
    const unsubscribe = subscribeApplicationResource(owner, 'news', read);
    vi.useFakeTimers();
    const { source } = connected({ ownerId: owner });
    // A source's backlog: one hint per article shown, each its own signal.
    for (let index = 0; index < 40; index += 1) {
      act(() =>
        source.emit({
          type: 'news_changed',
          user_id: owner,
          signal_id: `33333333-3333-4333-8333-${String(index).padStart(12, '0')}`,
          observed_at: '2026-12-01T10:00:00Z',
        })
      );
    }
    expect(read).toHaveBeenCalledOnce();
    act(() => vi.advanceTimersByTime(NEWS_SIGNAL_SPACING_MS));
    expect(read).toHaveBeenCalledTimes(2);
    act(() => vi.advanceTimersByTime(NEWS_SIGNAL_SPACING_MS * 4));
    expect(read).toHaveBeenCalledTimes(2);
    unsubscribe();
  });
  it('ignores malformed News hints and queued signals belonging to the previous account', async () => {
    const { subscribeApplicationResource } = await import('@/lib/application-resources');
    const firstRead = vi.fn(),
      secondRead = vi.fn();
    const firstStop = subscribeApplicationResource(owner, 'news', firstRead);
    const secondStop = subscribeApplicationResource(other, 'news', secondRead);
    const { rerender } = renderHook(
      ({ ownerId }) => useNotifications({ isAuthenticated: true, ownerId, enableFCM: false }),
      { initialProps: { ownerId: owner } }
    );
    const old = live();
    const news = {
      type: 'news_changed',
      user_id: owner,
      signal_id: '33333333-3333-4333-8333-333333333333',
      observed_at: '2026-12-01T10:00:00Z',
    };
    act(() => old.emit({ ...news, signal_id: 'invalid' }));
    rerender({ ownerId: other });
    act(() => old.emit(news));
    act(() => live().emit(news));
    expect(firstRead).not.toHaveBeenCalled();
    expect(secondRead).not.toHaveBeenCalled();
    act(() => live().emit({ ...news, user_id: other }));
    expect(secondRead).toHaveBeenCalledOnce();
    firstStop();
    secondStop();
  });
});
