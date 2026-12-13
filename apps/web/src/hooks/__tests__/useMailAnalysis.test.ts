/**
 * useMailAnalysis — the inbox analysis panel's read and its acts.
 *
 * The panel is read with its filter and page; the server's signal reads it again, never a poll;
 * the screen opened with the analysis on asks ONE read of the mailbox; a removed mail leaves the
 * page at once with the counts it stood in, and a refusal puts the page back; a failed mail asked
 * again is shown being analysed; an act never rejects and says how it went; the page grows up to
 * the API's bound and a filter starts it over.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  mailAnalysisCountsFixture,
  mailAnalysisPanelFixture,
  mailAnalysisRowFixture,
} from '@/__tests__/fixtures/mail-analysis';
import { act, renderHook, waitFor } from '@/__tests__/test-utils';
import { ApiError } from '@/lib/api-client';
import { useMailAnalysisSignalStore } from '@/stores/mailAnalysisStore';
import type { MailAnalysisPanel } from '@/types/mail-analysis';

const { api } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner' } }) }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: api,
}));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), error: vi.fn(), warn: vi.fn(), info: vi.fn() },
}));

import { MAIL_ANALYSIS_PAGE, MAIL_ANALYSIS_PAGE_MAX, useMailAnalysis } from '../useMailAnalysis';

let panel: MailAnalysisPanel;

beforeEach(() => {
  vi.clearAllMocks();
  panel = mailAnalysisPanelFixture({
    rows: [
      mailAnalysisRowFixture({ id: 'urgent', message_id: 'm-urgent', category: 'urgent' }),
      mailAnalysisRowFixture({
        id: 'failed',
        message_id: 'm-failed',
        category: null,
        status: 'failed',
      }),
    ],
    counts: mailAnalysisCountsFixture({ urgent: 1 }, { failed: 1 }),
    matching: 60,
  });
  api.get.mockImplementation(() => Promise.resolve(panel));
  api.post.mockResolvedValue(undefined);
  api.patch.mockResolvedValue(undefined);
});

async function rendered(mounted = true) {
  const hook = renderHook(() => useMailAnalysis(mounted));
  if (mounted) await waitFor(() => expect(hook.result.current.panel).toBeDefined());
  return hook;
}

function reads(): number {
  return api.get.mock.calls.filter(([path]) => path === '/mail-analysis').length;
}

function posts(path: string): number {
  return api.post.mock.calls.filter(([called]) => called === path).length;
}

/** The selections posted to a path, in order. */
function selections(path: string): unknown[] {
  return api.post.mock.calls.filter(([called]) => called === path).map(([, body]) => body);
}

describe('useMailAnalysis', () => {
  it('reads the panel with its page and asks one read of the mailbox', async () => {
    const { result, rerender } = await rendered();

    expect(api.get).toHaveBeenCalledWith('/mail-analysis', {
      params: { limit: MAIL_ANALYSIS_PAGE },
      signal: expect.any(AbortSignal),
    });
    await waitFor(() => expect(posts('/mail-analysis/read')).toBe(1));
    rerender();
    await act(async () => {
      await result.current.refresh({ unasked: true });
    });
    expect(posts('/mail-analysis/read')).toBe(1);
  });

  it('asks no read of a mailbox whose analysis is off, and reads nothing unmounted', async () => {
    panel = { ...panel, enabled: false };
    await rendered();
    renderHook(() => useMailAnalysis(false));

    expect(posts('/mail-analysis/read')).toBe(0);
    expect(reads()).toBe(1);
  });

  it('reads the panel again when the server says it changed', async () => {
    await rendered();
    const before = reads();

    act(() => useMailAnalysisSignalStore.getState().requestRefresh());

    await waitFor(() => expect(reads()).toBe(before + 1));
  });

  it('takes a removed mail out at once, with the counts it stood in', async () => {
    let answer!: () => void;
    api.post.mockImplementation((path: string) =>
      path.endsWith('/dismiss') ? new Promise<void>(resolve => (answer = resolve)) : undefined
    );
    const { result } = await rendered();

    let outcome: unknown;
    act(() => {
      void result.current.dismiss(['urgent']).then(value => (outcome = value));
    });

    expect(selections('/mail-analysis/items/dismiss')).toEqual([{ row_ids: ['urgent'] }]);
    expect(result.current.panel?.rows.map(row => row.id)).toEqual(['failed']);
    expect(result.current.panel?.counts.by_category.urgent).toBe(0);
    expect(result.current.pending.has('urgent')).toBe(true);
    await act(async () => answer());
    expect(outcome).toEqual({ done: true });
    expect(result.current.pending.has('urgent')).toBe(false);
  });

  it('puts the page back when the removal is refused, and says so without rejecting', async () => {
    const refusal = new ApiError('not found', 404);
    api.post.mockImplementation((path: string) =>
      path.endsWith('/dismiss') ? Promise.reject(refusal) : Promise.resolve()
    );
    // The panel read after the refusal still holds the row.
    const { result } = await rendered();

    let outcome: unknown;
    await act(async () => {
      outcome = await result.current.dismiss(['urgent']);
    });

    expect(outcome).toEqual({ done: false, error: refusal });
    expect(result.current.panel?.rows.map(row => row.id)).toEqual(['urgent', 'failed']);
  });

  it('shows a failed mail asked again as being analysed', async () => {
    let answer!: () => void;
    api.post.mockImplementation((path: string) =>
      path.endsWith('/retry') ? new Promise<void>(resolve => (answer = resolve)) : undefined
    );
    const { result } = await rendered();

    act(() => {
      void result.current.retry('failed');
    });

    expect(result.current.panel?.rows[1]).toMatchObject({ status: 'pending', error_code: null });
    const counts = result.current.panel?.counts;
    expect([counts?.failed, counts?.pending, counts?.total]).toEqual([0, 1, 2]);
    expect(posts('/mail-analysis/items/failed/retry')).toBe(1);
    await act(async () => answer());
  });

  it('takes a mail put in the trash out of the panel at once, the act telling the server', async () => {
    const { result } = await rendered();
    const refused = vi.fn<(ids: string[]) => Promise<readonly string[]>>().mockResolvedValue([]);
    const trashed = vi.fn<(ids: string[]) => Promise<readonly string[]>>(ids =>
      Promise.resolve(ids)
    );
    const before = reads();

    await act(async () => {
      await result.current.trash(['urgent'], refused);
    });
    // The Tools' act refused (and said why): the mail is in the inbox, its row stays.
    expect(refused).toHaveBeenCalledWith(['m-urgent']);
    expect(result.current.panel?.rows.map(row => row.id)).toEqual(['urgent', 'failed']);
    expect(reads()).toBe(before);

    let answer!: (read: MailAnalysisPanel) => void;
    api.get.mockImplementation(() => new Promise<MailAnalysisPanel>(resolve => (answer = resolve)));
    act(() => {
      void result.current.trash(['urgent'], trashed);
    });
    await waitFor(() => expect(reads()).toBe(before + 1));
    // Out of the page before the server answers, with the count it stood in.
    expect(result.current.panel?.rows.map(row => row.id)).toEqual(['failed']);
    expect(result.current.panel?.counts.by_category.urgent).toBe(0);
    // The act told the analysis itself (`shared/inbox_moves`, 2026-12-03): the panel posts
    // nothing of its own.
    expect(api.post.mock.calls.filter(([path]) => String(path).includes('/items/'))).toEqual([]);
    await act(async () => answer({ ...panel, rows: panel.rows.slice(1) }));
  });

  it('files a mail under its proposed label through the Tools, its proposal settled at once', async () => {
    const label = { kind: 'label' as const, ref: 'Label_1', name: 'Factures' };
    panel = { ...panel, rows: [{ ...panel.rows[0], label }, panel.rows[1]] };
    const { result } = await rendered();
    const refused = vi.fn().mockResolvedValue(false);
    // The Tools' act told the analysis, which settled the proposal: the server reads it so.
    const filed = vi.fn(() => {
      panel = { ...panel, rows: [{ ...panel.rows[0], label: null }, panel.rows[1]] };
      return Promise.resolve(true);
    });
    const before = reads();

    await act(async () => {
      await result.current.file('urgent', refused);
    });
    // The Tools' act refused (and said why): the proposal stands.
    expect(refused).toHaveBeenCalledWith('m-urgent', label);
    expect(result.current.panel?.rows[0].label).toEqual(label);
    expect(reads()).toBe(before);

    await act(async () => {
      await result.current.file('urgent', filed);
    });
    // A label keeps the mail in the inbox: its row stays, its proposal settled, read again.
    expect(result.current.panel?.rows.map(row => row.id)).toEqual(['urgent', 'failed']);
    expect(result.current.panel?.rows[0].label).toBeNull();
    expect(reads()).toBe(before + 1);
  });

  it('files a mail into its proposed folder: it leaves the inbox, and the panel', async () => {
    const label = { kind: 'folder' as const, ref: 'Factures/2026', name: '2026' };
    panel = { ...panel, rows: [{ ...panel.rows[0], label }, panel.rows[1]] };
    const { result } = await rendered();
    let answer!: (read: MailAnalysisPanel) => void;
    api.get.mockImplementation(() => new Promise<MailAnalysisPanel>(resolve => (answer = resolve)));

    act(() => {
      void result.current.file('urgent', vi.fn().mockResolvedValue(true));
    });

    await waitFor(() => expect(result.current.panel?.rows.map(row => row.id)).toEqual(['failed']));
    await act(async () => answer({ ...panel, rows: panel.rows.slice(1) }));
  });

  it('trashes a section at once, only the mails that went leaving the panel', async () => {
    const { result } = await rendered();
    let answer!: (read: MailAnalysisPanel) => void;
    api.get.mockImplementation(() => new Promise<MailAnalysisPanel>(resolve => (answer = resolve)));
    // The Tools' act put one in the trash and refused the other (it said why).
    const partly = vi
      .fn<(ids: string[]) => Promise<readonly string[]>>()
      .mockResolvedValue(['m-failed']);

    act(() => {
      void result.current.trash(['urgent', 'failed'], partly);
    });

    await waitFor(() => expect(result.current.panel?.rows.map(row => row.id)).toEqual(['urgent']));
    expect(partly).toHaveBeenCalledTimes(1);
    expect(partly).toHaveBeenCalledWith(['m-urgent', 'm-failed']);
    await act(async () => answer({ ...panel, rows: panel.rows.slice(0, 1) }));
  });

  it('removes a section in one act', async () => {
    const { result } = await rendered();

    await act(async () => {
      await result.current.dismiss(['urgent', 'failed']);
    });

    expect(selections('/mail-analysis/items/dismiss')).toEqual([{ row_ids: ['urgent', 'failed'] }]);
  });

  it('takes no second act on a mail whose act is on its way', async () => {
    api.post.mockImplementation((path: string) =>
      path.endsWith('/dismiss') ? new Promise<void>(() => undefined) : Promise.resolve()
    );
    const { result } = await rendered();

    act(() => {
      void result.current.dismiss(['urgent']);
      void result.current.dismiss(['urgent']);
    });

    expect(posts('/mail-analysis/items/dismiss')).toBe(1);
  });

  it('turns the analysis on, then reads the panel; a refusal is said, never thrown', async () => {
    const { result } = await rendered();
    const before = reads();

    let outcome: unknown;
    await act(async () => {
      outcome = await result.current.setEnabled(true);
    });
    expect(api.patch).toHaveBeenCalledWith('/mail-analysis/settings', { enabled: true }, undefined);
    expect(outcome).toEqual({ done: true });
    expect(reads()).toBe(before + 1);

    const refusal = new ApiError('capability_disabled', 403);
    api.patch.mockRejectedValueOnce(refusal);
    await act(async () => {
      outcome = await result.current.setEnabled(true);
    });
    expect(outcome).toEqual({ done: false, error: refusal });
    expect(result.current.switching).toBe(false);
  });

  it('asks the whole inbox, or everything again, and reads the panel after', async () => {
    const { result } = await rendered();
    const before = reads();

    await act(async () => {
      await result.current.askWholeInbox(false);
      await result.current.askWholeInbox(true);
    });

    expect(
      api.post.mock.calls
        .filter(([path]) => path === '/mail-analysis/whole-inbox')
        .map(([, body]) => body)
    ).toEqual([{ again: false }, { again: true }]);
    expect(reads()).toBe(before + 2);
  });

  it('saves whether a first document is read, as the person chose', async () => {
    const { result } = await rendered();

    await act(async () => {
      await result.current.setAttachmentText(false);
    });

    expect(api.patch).toHaveBeenCalledWith(
      '/mail-analysis/settings',
      { attachment_text_enabled: false },
      undefined
    );
  });

  it('grows the page up to the bound, and a filter starts it over', async () => {
    const { result } = await rendered();
    expect(result.current.canShowMore).toBe(true);

    act(() => result.current.showMore());
    await waitFor(() =>
      expect(api.get).toHaveBeenLastCalledWith('/mail-analysis', {
        params: { limit: MAIL_ANALYSIS_PAGE * 2 },
        signal: expect.any(AbortSignal),
      })
    );
    for (let step = 0; step < 10; step += 1) act(() => result.current.showMore());
    await waitFor(() =>
      expect(api.get).toHaveBeenLastCalledWith('/mail-analysis', {
        params: { limit: MAIL_ANALYSIS_PAGE_MAX },
        signal: expect.any(AbortSignal),
      })
    );

    act(() => result.current.setCategory('urgent'));
    await waitFor(() =>
      expect(api.get).toHaveBeenLastCalledWith('/mail-analysis', {
        params: { limit: MAIL_ANALYSIS_PAGE, category: 'urgent' },
        signal: expect.any(AbortSignal),
      })
    );
  });
});
