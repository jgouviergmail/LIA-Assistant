import { act, renderHook, waitFor } from '@/__tests__/test-utils';
import { beforeEach, afterEach, describe, it, expect, vi } from 'vitest';
import { handOff, handoffStore, setHandoffOwner } from '@/lib/workbench/handoff';
import { useHandoff, useHandoffNavigation, useHandoffOwner } from '../useHandoff';
const { account, push, info, app } = vi.hoisted(() => ({
  account: { id: 'owner' },
  push: vi.fn(),
  info: vi.fn(),
  /** What GET /config answers when a handover asks: unreadable, or with the Tools on. */
  app: {
    config: null as { features: { workbench_enabled: boolean } } | null,
    read: vi.fn(),
  },
}));
vi.mock('@/lib/api-client', () => ({
  default: {
    get: (path: string) => {
      app.read(path);
      return app.config ? Promise.resolve(app.config) : Promise.reject(new Error('unreadable'));
    },
  },
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: account.id } }) }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));
vi.mock('sonner', () => ({ toast: { info } }));
beforeEach(() => {
  account.id = 'owner';
  app.config = null;
  setHandoffOwner('owner');
  vi.clearAllMocks();
});
afterEach(() => setHandoffOwner(null));

describe('native form handover', () => {
  it('routes reminder and ticket proposals without putting their content in a URL', async () => {
    const { result } = renderHook(() => useHandoffNavigation('fr'));
    // Mounted everywhere, the hook asks the instance nothing until a handover needs it.
    expect(app.read).not.toHaveBeenCalled();
    act(() =>
      result.current({
        kind: 'reminder',
        reminder: { content: 'Private reminder', recurrence: null },
      })
    );
    // An unreadable configuration: the reminder goes where every instance receives it.
    await waitFor(() =>
      expect(push).toHaveBeenLastCalledWith('/fr/dashboard/settings?section=reminders')
    );
    expect(app.read).toHaveBeenCalledExactlyOnceWith('/config');
    act(() =>
      result.current({ kind: 'ticket', ticket: { title: 'Private ticket', description: 'Source' } })
    );
    expect(push).toHaveBeenLastCalledWith('/dashboard/workboard');
    // A ticket's place depends on nothing the instance offers: no second read.
    expect(app.read).toHaveBeenCalledTimes(1);
    expect(push.mock.calls.flat().join('')).not.toContain('Private');
  });
  it('hands a reminder to its page of the Tools where the instance offers them', async () => {
    app.config = { features: { workbench_enabled: true } };
    const { result } = renderHook(() => useHandoffNavigation('fr'));
    act(() =>
      result.current({
        kind: 'reminder',
        reminder: { content: 'Private reminder', recurrence: null },
      })
    );
    await waitFor(() =>
      expect(push).toHaveBeenLastCalledWith(expect.stringMatching(/\/dashboard\/tools\/reminders$/))
    );
    expect(push.mock.calls.flat().join('')).not.toContain('Private');
  });
  it('drops a reminder’s navigation when the account changed while the instance was read', async () => {
    app.config = { features: { workbench_enabled: true } };
    const { result, rerender } = renderHook(() => useHandoffNavigation('fr'));
    act(() =>
      result.current({
        kind: 'reminder',
        reminder: { content: 'Private reminder', recurrence: null },
      })
    );
    account.id = 'someone-else';
    rerender();
    await waitFor(() => expect(app.read).toHaveBeenCalled());
    await Promise.resolve();
    expect(push).not.toHaveBeenCalled();
  });
  it('receives successive proposals on an already mounted page once each', () => {
    const receive = vi.fn();
    const { rerender } = renderHook(() => useHandoff('task', true, receive));
    act(() => {
      handOff('owner', { kind: 'task', title: 'First', notes: '' });
    });
    rerender();
    expect(receive).toHaveBeenCalledTimes(1);
    act(() => {
      handOff('owner', { kind: 'task', title: 'Second', notes: '' });
    });
    expect(receive).toHaveBeenCalledTimes(2);
    expect(receive.mock.calls[1][0].title).toBe('Second');
  });
  it('waits for availability and protects a form until it closes', () => {
    const receive = vi.fn();
    const { rerender } = renderHook(({ ready, busy }) => useHandoff('task', ready, receive, busy), {
      initialProps: { ready: false, busy: false },
    });
    act(() => {
      handOff('owner', { kind: 'task', title: 'Waiting', notes: '' });
    });
    expect(receive).not.toHaveBeenCalled();
    rerender({ ready: true, busy: true });
    expect(receive).not.toHaveBeenCalled();
    expect(info).toHaveBeenCalledOnce();
    expect(handoffStore.getSnapshot()).not.toBeNull();
    rerender({ ready: true, busy: false });
    expect(receive).toHaveBeenCalledOnce();
    expect(handoffStore.getSnapshot()).toBeNull();
  });
  it('purges at auth transition, and old A-B-A navigation callbacks cannot publish', () => {
    const { result, rerender } = renderHook(() => {
      useHandoffOwner(account.id);
      return useHandoffNavigation('fr');
    });
    const old = result.current;
    act(() => old({ kind: 'memory', memory: { content: 'Private words', category: 'personal' } }));
    expect(push).toHaveBeenCalledWith('/fr/dashboard/settings?section=memories');
    expect(push.mock.calls.flat().join('')).not.toContain('Private');
    account.id = 'other';
    rerender();
    expect(handoffStore.getSnapshot()).toBeNull();
    account.id = 'owner';
    rerender();
    act(() => old({ kind: 'task', title: 'Late private result', notes: '' }));
    expect(push).toHaveBeenCalledOnce();
    expect(handoffStore.getSnapshot()).toBeNull();
  });
});
