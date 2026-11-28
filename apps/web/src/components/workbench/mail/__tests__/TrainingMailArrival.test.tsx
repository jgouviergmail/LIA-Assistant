import { describe, expect, it, vi, afterEach } from 'vitest';
import { act, render, waitFor } from '@/__tests__/test-utils';
import { TrainingMailArrival } from '../TrainingMailArrival';
import type { ComposerSlot } from '../useMailScreen';
import type { TrainingMailHandoff } from '@/types/training';

vi.mock('next/navigation', () => ({
  useSearchParams: () => new URLSearchParams('training_handoff=selected'),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner', is_active: true } }) }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
const ready: TrainingMailHandoff = {
  id: 'selected',
  state: 'ready',
  body: 'Chosen text',
  draft_id: null,
  server_now: '2026-11-17T12:00:00Z',
  expires_at: '2026-11-17T12:01:00Z',
  poll_seconds: 3,
};
afterEach(() => vi.unstubAllGlobals());

describe('native mail arrival', () => {
  it('opens only selected words with the same opaque identity and no guessed recipient or subject', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockImplementation(async () => Response.json(ready))
    );
    const slot: ComposerSlot = { composer: null, compose: vi.fn(), close: vi.fn() };
    const view = render(<TrainingMailArrival slot={slot} lng="en" />);
    await waitFor(() => expect(slot.compose).toHaveBeenCalledOnce());
    expect(slot.compose).toHaveBeenCalledWith({
      kind: 'new',
      body: 'Chosen text',
      training: {
        id: 'selected',
        owner_id: 'owner',
        server_now: ready.server_now,
        expires_at: ready.expires_at,
        poll_seconds: 3,
      },
    });
    view.rerender(
      <TrainingMailArrival
        slot={{ ...slot, composer: { id: 1, target: { kind: 'new' } } }}
        lng="en"
      />
    );
    view.rerender(<TrainingMailArrival slot={slot} lng="en" />);
    await act(async () => {});
    expect(slot.compose).toHaveBeenCalledOnce();
  });

  it('keeps another composition and rechecks the source when it closes', async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => Response.json(ready));
    vi.stubGlobal('fetch', fetcher);
    const slot: ComposerSlot = {
      composer: { id: 1, target: { kind: 'new', body: 'Independent draft' } },
      compose: vi.fn(),
      close: vi.fn(),
    };
    const view = render(<TrainingMailArrival slot={slot} lng="en" />);
    await waitFor(() => expect(fetcher).toHaveBeenCalledOnce());
    expect(slot.compose).not.toHaveBeenCalled();
    fetcher.mockImplementation(async () => Response.json({ detail: 'Revoked' }, { status: 410 }));
    view.rerender(<TrainingMailArrival slot={{ ...slot, composer: null }} lng="en" />);
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(slot.compose).not.toHaveBeenCalled();
  });

  it.each(['saved', 'running', 'unknown'] as const)(
    'never creates a new composition for %s adoption',
    async state => {
      vi.stubGlobal(
        'fetch',
        vi
          .fn<typeof fetch>()
          .mockImplementation(async () => Response.json({ ...ready, body: null, state }))
      );
      const slot: ComposerSlot = { composer: null, compose: vi.fn(), close: vi.fn() };
      render(<TrainingMailArrival slot={slot} lng="en" />);
      await act(async () => {});
      expect(slot.compose).not.toHaveBeenCalled();
    }
  );
});
