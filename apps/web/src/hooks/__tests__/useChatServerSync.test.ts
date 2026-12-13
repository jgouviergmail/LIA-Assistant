/**
 * useChatServerSync — what keeps the chat in step with elsewhere (ADR-320).
 *
 * The behaviour this pins changed on purpose: a reminder, a proactive
 * notification or a routine used to BUILD a bubble here (under an id no row
 * carries — it came back a second time at the next read) or to REPLACE the
 * whole list. Each now keeps its toast and asks for a sync; the message reaches
 * the thread as the row the server archived.
 */

import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import apiClient from '@/lib/api-client';
import { appConfigFixture } from '@/__tests__/fixtures/app-config';

import type { UseChatServerSyncOptions } from '@/hooks/useChatServerSync';
import type { UseNotificationsOptions } from '@/hooks/useNotifications';

const requestSync = vi.fn();
const requestReset = vi.fn();
const syncOptions = vi.hoisted(() => ({ last: null as Record<string, unknown> | null }));
vi.mock('@/hooks/useConversationSync', () => ({
  useConversationSync: (options: Record<string, unknown>) => {
    syncOptions.last = options;
    return { requestSync, requestReset };
  },
}));

const notificationOptions = vi.hoisted(() => ({ last: null as UseNotificationsOptions | null }));
vi.mock('@/hooks/useNotifications', () => ({
  useNotifications: (options: UseNotificationsOptions) => {
    notificationOptions.last = options;
    return {};
  },
}));

const toast = vi.hoisted(() => ({ info: vi.fn() }));
vi.mock('sonner', () => ({ toast }));

import { useChatServerSync } from '@/hooks/useChatServerSync';
import { proactiveToastPresentation } from '@/hooks/useNotificationToasts';

function options(overrides: Partial<UseChatServerSyncOptions> = {}): UseChatServerSyncOptions {
  return {
    owner: { id: 'owner-a' },
    signedIn: true,
    authLoading: false,
    apiAvailable: true,
    isTyping: false,
    historyView: false,
    isLoadingOlder: false,
    messages: [],
    readNewestPage: vi.fn(),
    mergeServerPage: vi.fn(),
    clearMessages: vi.fn(),
    setApiTotals: vi.fn(),
    setHasMoreOlder: vi.fn(),
    setOldestCursor: vi.fn(),
    onNotification: vi.fn(),
    hydratePendingHitl: vi.fn(async () => {}),
    ...overrides,
  };
}

const handlers = () => notificationOptions.last as UseNotificationsOptions;

beforeEach(() => {
  vi.clearAllMocks();
  vi.spyOn(apiClient, 'get').mockResolvedValue(appConfigFixture());
});

describe('useChatServerSync — notifications keep their toast and ask for a sync', () => {
  it('a reminder builds no bubble: a toast, then the archived row through the sync', async () => {
    await act(async () => renderHook(() => useChatServerSync(options())));

    handlers().onReminder?.('<p>Appeler Marie</p>', 'r1');

    // Keyed by what it announces: a second listener of the same notification updates it.
    expect(toast.info).toHaveBeenCalledWith('Appeler Marie', {
      id: 'notification:reminder:r1:',
      duration: 5000,
    });
    expect(requestSync).toHaveBeenCalledWith('notification');
  });

  it('a proactive notification and a routine result do the same', async () => {
    await act(async () => renderHook(() => useChatServerSync(options())));

    handlers().onProactiveNotification?.('Du nouveau', 'target', { interest_topic: 'Jardin' });
    handlers().onScheduledAction?.('Résumé du matin', 'a1', 'Briefing');

    expect(toast.info).toHaveBeenCalledTimes(2);
    expect(requestSync).toHaveBeenCalledTimes(2);
  });

  it('keys a toast by what it announces, so a second listener updates it rather than stack one', async () => {
    await act(async () => renderHook(() => useChatServerSync(options())));

    handlers().onProactiveNotification?.('Du nouveau', 'target', { interest_topic: 'Jardin' });
    handlers().onProactiveNotification?.('Du nouveau', 'target', { interest_topic: 'Jardin' });

    const ids = toast.info.mock.calls.map(call => (call[1] as { id?: string } | undefined)?.id);
    expect(ids).toEqual(['notification:proactive:target', 'notification:proactive:target']);
  });

  it('a notification whose toast the person switched off syncs, and shows nothing', async () => {
    await act(async () => renderHook(() => useChatServerSync(options())));

    handlers().onReminder?.('<p>Appeler Marie</p>', 'r1', undefined, false);
    handlers().onProactiveNotification?.('Du nouveau', 't', { interest_topic: 'Jardin' }, false);
    handlers().onScheduledAction?.('Résumé du matin', 'a1', 'Briefing', undefined, false);

    expect(toast.info).not.toHaveBeenCalled();
    expect(requestSync).toHaveBeenCalledTimes(3);
  });

  it('a relayed live turn says its sentence and syncs (ADR-301)', async () => {
    await act(async () => renderHook(() => useChatServerSync(options())));

    handlers().onProactiveNotification?.('Ta session est dans le fil', 't', {
      event: 'live_relay',
    });

    expect(toast.info).toHaveBeenCalledWith('Ta session est dans le fil', {
      id: 'notification:proactive:t',
      duration: 5000,
    });
    expect(requestSync).toHaveBeenCalledWith('notification');
  });
});

describe('useChatServerSync — the thread sync signals', () => {
  it('ignores another discussion signal while still refreshing the catalogue', async () => {
    const onCatalogueChange = vi.fn();
    await act(async () =>
      renderHook(() =>
        useChatServerSync(
          options({
            selection: { conversation_id: 'annex', conversation_revision: 2 },
            isMain: false,
            onCatalogueChange,
          })
        )
      )
    );
    handlers().onConversationEvent?.({ type: 'conversation_reset', conversation_id: 'main' });
    handlers().onReminder?.('reminder', 'r');
    expect(requestReset).not.toHaveBeenCalled();
    expect(requestSync).not.toHaveBeenCalled();
    expect(onCatalogueChange).toHaveBeenCalled();
    handlers().onConversationEvent?.({ type: 'conversation_updated', conversation_id: 'annex' });
    expect(requestSync).toHaveBeenCalledWith('signal');
  });
  it('revalidates a targeted reset without clearing a possibly newer generation', async () => {
    const onSelectedReset = vi.fn();
    await act(async () =>
      renderHook(() =>
        useChatServerSync(
          options({
            selection: { conversation_id: 'annex', conversation_revision: 4 },
            isMain: false,
            onSelectedReset,
          })
        )
      )
    );
    // Pub/Sub delivery may lag behind a reset and a later message on generation 4.
    handlers().onConversationEvent?.({ type: 'conversation_reset', conversation_id: 'annex' });
    expect(onSelectedReset).toHaveBeenCalledOnce();
    expect(requestReset).not.toHaveBeenCalled();
  });

  it('a slow pending-approval read does not delay newly archived messages', async () => {
    let release!: () => void;
    const pending = new Promise<void>(resolve => {
      release = resolve;
    });
    const page = { messages: [], hasMore: false, nextCursor: null };
    const opts = options({
      readNewestPage: vi.fn(async () => page),
      hydratePendingHitl: () => pending,
    });
    await act(async () => renderHook(() => useChatServerSync(opts)));
    let delivered: unknown;
    const reading = (syncOptions.last?.readNewestPage as () => Promise<unknown>)().then(value => {
      delivered = value;
    });
    try {
      await vi.waitFor(() => expect(delivered).toEqual(page), { timeout: 500 });
    } finally {
      release();
      await reading;
    }
  });
  it('a server-page read also reconciles the pending approval', async () => {
    const opts = options({
      readNewestPage: vi.fn(async () => ({ messages: [], hasMore: false, nextCursor: null })),
    });
    await act(async () => renderHook(() => useChatServerSync(opts)));
    await (syncOptions.last?.readNewestPage as () => Promise<unknown>)();
    expect(opts.hydratePendingHitl).toHaveBeenCalledOnce();
  });
  it('a change asks for a sync, a reset asks for a reset', async () => {
    await act(async () => renderHook(() => useChatServerSync(options())));

    handlers().onConversationEvent?.({ type: 'conversation_updated', conversation_id: 'main' });
    handlers().onConversationEvent?.({ type: 'conversation_reset', conversation_id: 'main' });

    expect(requestSync).toHaveBeenCalledWith('signal');
    expect(requestReset).toHaveBeenCalledTimes(1);
  });

  it('Main shown without coordinates keeps its thread when ANOTHER discussion is reset', async () => {
    const onCatalogueChange = vi.fn();
    await act(async () =>
      renderHook(() => useChatServerSync(options({ conversationId: 'main', onCatalogueChange })))
    );

    // An annex emptied or deleted on another device publishes on the same channel.
    handlers().onConversationEvent?.({ type: 'conversation_reset', conversation_id: 'annex' });
    handlers().onConversationEvent?.({ type: 'conversation_updated', conversation_id: 'annex' });
    expect(requestReset).not.toHaveBeenCalled();
    expect(requestSync).not.toHaveBeenCalled();
    expect(onCatalogueChange).toHaveBeenCalledTimes(2);

    handlers().onConversationEvent?.({ type: 'conversation_reset', conversation_id: 'main' });
    expect(requestReset).toHaveBeenCalledOnce();
  });

  it('a reopened stream catches up what Pub/Sub dropped', async () => {
    await act(async () => renderHook(() => useChatServerSync(options())));

    handlers().onReconnected?.();

    expect(requestSync).toHaveBeenCalledWith('reconnected');
  });

  it('a reset empties the thread, its totals and its pagination', async () => {
    const opts = options();
    await act(async () => renderHook(() => useChatServerSync(opts)));

    (syncOptions.last?.onReset as () => void)();

    expect(opts.clearMessages).toHaveBeenCalled();
    expect(opts.setApiTotals).toHaveBeenCalledWith(null);
    expect(opts.setHasMoreOlder).toHaveBeenCalledWith(false);
    expect(opts.setOldestCursor).toHaveBeenCalledWith(null);
  });
});

describe('useChatServerSync — when the thread may be touched', () => {
  it.each([
    [{ isTyping: true }, true],
    [{ historyView: true }, true],
    [{ isLoadingOlder: true }, true],
    [{}, false],
  ])('blocked for %o → %s', async (overrides, blocked) => {
    await act(async () => renderHook(() => useChatServerSync(options(overrides))));

    expect(syncOptions.last?.blocked).toBe(blocked);
  });

  it('syncs only for a signed-in account whose API answers', async () => {
    await act(async () => renderHook(() => useChatServerSync(options({ apiAvailable: false }))));
    expect(syncOptions.last?.enabled).toBe(false);

    await act(async () => renderHook(() => useChatServerSync(options({ signedIn: false }))));
    expect(syncOptions.last?.enabled).toBe(false);
    expect(handlers().isAuthenticated).toBe(false);
  });
});

describe('proactiveToastPresentation', () => {
  it('tints a peer notification and names its sender', () => {
    expect(
      proactiveToastPresentation({ type: 'proactive_peer_message', sender_name: 'Claire' })
    ).toEqual({ message: '🤝 Claire', className: '!bg-primary/10 !border-primary/25' });
  });

  it('titles an interest with its topic, and falls back to a generic title', () => {
    expect(proactiveToastPresentation({ interest_topic: 'Jardin' }).message).toBe('💡 Jardin');
    expect(proactiveToastPresentation(undefined).message).toBe('💡 Info');
  });
});

it('a sensitive discussion syncs its archive without exposing its content in a toast', async () => {
  await act(async () => renderHook(() => useChatServerSync(options())));
  handlers().onProactiveNotification?.('PRIVATE FIXTURE', 'opening', {
    type: 'proactive_discussion',
    sensitive_in_app_only: true,
  });
  expect(requestSync).toHaveBeenCalledWith('notification');
  expect(JSON.stringify(toast.info.mock.calls)).not.toContain('PRIVATE FIXTURE');
});

// Each test owns the configuration request its real notification hook starts.
afterEach(() => vi.restoreAllMocks());
