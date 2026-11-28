/**
 * Lost originals in the RAG admin console (ADR-395 §7): a survey read on
 * demand, never on mount (it walks every document); a restoration that never
 * starts from a single click, says what it will attempt, and is followed by
 * the server's own word on what runs and what is still lost.
 *
 * The real hooks run over a stubbed `fetch`, so the URL building, the coded
 * refusals and the re-read after a restoration stay in the loop.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { LostOriginalsRestoration, LostOriginalsSurvey } from '@/types/rag-spaces';

const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import { AdminLostOriginalsPanel } from '../AdminLostOriginalsPanel';

const KEY = 'settings.admin.ragSpaces.lostOriginals';

function survey(over: Partial<LostOriginalsSurvey> = {}): LostOriginalsSurvey {
  return {
    checked: 5123,
    lost_by_source: { mail: 2563, drive: 13, upload: 47 },
    accounts: 3,
    restorable: 2576,
    left_to_person: 47,
    running: false,
    ...over,
  };
}

/** A real `Response`, so the client's own parsing stays in the loop. */
function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

let fetchMock: ReturnType<typeof vi.fn>;

/** Each survey read takes the next body (the last one repeats); the restore answers once. */
function stubTransport(
  surveys: Array<LostOriginalsSurvey | Response>,
  restore: LostOriginalsRestoration | Response = {
    from_sources: 2576,
    from_records: 0,
    left_to_person: 47,
  }
) {
  let reads = 0;
  fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (init?.method === 'POST' && url.includes('/rag-spaces/admin/originals/restore')) {
      return Promise.resolve(restore instanceof Response ? restore : json(restore, 202));
    }
    if (url.includes('/rag-spaces/admin/originals')) {
      const next = surveys[Math.min(reads, surveys.length - 1)];
      reads += 1;
      return Promise.resolve(next instanceof Response ? next : json(next));
    }
    return Promise.reject(new Error(`unexpected request ${url}`));
  });
  vi.stubGlobal('fetch', fetchMock);
}

function surveyReads(): number {
  return fetchMock.mock.calls.filter(
    ([url, init]) => String(url).includes('/admin/originals') && init?.method !== 'POST'
  ).length;
}

function restoreCalls(): number {
  return fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST').length;
}

function render() {
  return renderWithProviders(<AdminLostOriginalsPanel lng="en" />);
}

async function checkNow(user: ReturnType<typeof render>['user']) {
  await user.click(screen.getByRole('button', { name: `${KEY}.check` }));
}

beforeEach(() => {
  vi.clearAllMocks();
  stubTransport([survey()]);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('AdminLostOriginalsPanel — the survey', () => {
  it('never walks the documents on mount', async () => {
    render();
    expect(screen.getByRole('heading', { level: 4, name: `${KEY}.title` })).toBeInTheDocument();
    // Let the hook's deferred effect settle: it must not read.
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('counts what is lost, by type, and who alone can bring an upload back', async () => {
    const { user } = render();
    await checkNow(user);

    expect(await screen.findByText('5,123')).toBeInTheDocument();
    expect(screen.getByText('2,623')).toBeInTheDocument(); // restorable + left to the person
    expect(screen.getByText('2,576')).toBeInTheDocument();
    const bySource = screen.getByRole('list', { name: `${KEY}.bySource` });
    const kinds = within(bySource)
      .getAllByRole('listitem')
      .map(item => item.textContent);
    expect(kinds).toEqual([
      'spaces.mail.source_type_mail · 2,563',
      'spaces.drive.source_type_drive · 13',
      'spaces.drive.source_type_upload · 47',
    ]);
    expect(screen.getByText(`${KEY}.leftToPerson`)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: `${KEY}.restore` })).toBeInTheDocument();
  });

  it('says when nothing is lost, and offers nothing to restore', async () => {
    stubTransport([survey({ lost_by_source: {}, accounts: 0, restorable: 0, left_to_person: 0 })]);
    const { user } = render();
    await checkNow(user);

    expect(await screen.findByText(`${KEY}.none`)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${KEY}.restore` })).not.toBeInTheDocument();
  });

  it('says when there is no personal document at all', async () => {
    stubTransport([
      survey({ checked: 0, lost_by_source: {}, accounts: 0, restorable: 0, left_to_person: 0 }),
    ]);
    const { user } = render();
    await checkNow(user);

    expect(await screen.findByText(`${KEY}.noDocuments`)).toBeInTheDocument();
  });

  it('offers nothing to restore when only uploads are lost', async () => {
    stubTransport([survey({ lost_by_source: { upload: 4 }, restorable: 0, left_to_person: 4 })]);
    const { user } = render();
    await checkNow(user);

    expect(await screen.findByText(`${KEY}.leftToPerson`)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${KEY}.restore` })).not.toBeInTheDocument();
  });

  it('says a failed check, and keeps the button to try again', async () => {
    stubTransport([json({ detail: 'boom' }, 500)]);
    const { user } = render();
    await checkNow(user);

    expect(await screen.findByRole('alert')).toHaveTextContent(`${KEY}.checkError`);
    expect(screen.getByRole('button', { name: `${KEY}.check` })).toBeInTheDocument();
  });
});

describe('AdminLostOriginalsPanel — the restoration', () => {
  it('never starts without an explicit confirmation', async () => {
    const { user } = render();
    await checkNow(user);
    await user.click(await screen.findByRole('button', { name: `${KEY}.restore` }));

    const dialog = await screen.findByRole('alertdialog');
    expect(within(dialog).getByText(`${KEY}.confirmTitle`)).toBeInTheDocument();
    expect(within(dialog).getAllByRole('listitem')).toHaveLength(2);
    await user.click(within(dialog).getByRole('button', { name: 'common.cancel' }));

    expect(restoreCalls()).toBe(0);
  });

  it('starts once confirmed, says what it attempts, then reads the server again', async () => {
    stubTransport([survey(), survey({ running: true })]);
    const { user } = render();
    await checkNow(user);
    await user.click(await screen.findByRole('button', { name: `${KEY}.restore` }));
    await user.click(await screen.findByRole('button', { name: `${KEY}.confirmAction` }));

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith(`${KEY}.restoreStarted`));
    expect(restoreCalls()).toBe(1);
    await waitFor(() => expect(surveyReads()).toBe(2));
    expect(await screen.findByText(`${KEY}.running`)).toBeInTheDocument();
  });

  it('distinguishes a restoration already running from a failure', async () => {
    stubTransport([survey()], json({ detail: { code: 'originals_restoration_running' } }, 409));
    const { user } = render();
    await checkNow(user);
    await user.click(await screen.findByRole('button', { name: `${KEY}.restore` }));
    await user.click(await screen.findByRole('button', { name: `${KEY}.confirmAction` }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(`${KEY}.restoreRunning`));
    expect(toast.success).not.toHaveBeenCalled();
  });

  it('reports a restoration that could not start', async () => {
    stubTransport([survey()], json({ detail: { code: 'originals_restoration_unavailable' } }, 503));
    const { user } = render();
    await checkNow(user);
    await user.click(await screen.findByRole('button', { name: `${KEY}.restore` }));
    await user.click(await screen.findByRole('button', { name: `${KEY}.confirmAction` }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(`${KEY}.restoreError`));
  });

  it('says when no source can bring anything back after all', async () => {
    stubTransport([survey()], { from_sources: 0, from_records: 0, left_to_person: 47 });
    const { user } = render();
    await checkNow(user);
    await user.click(await screen.findByRole('button', { name: `${KEY}.restore` }));
    await user.click(await screen.findByRole('button', { name: `${KEY}.confirmAction` }));

    await waitFor(() => expect(toast.info).toHaveBeenCalledWith(`${KEY}.restoreNothing`));
    expect(toast.success).not.toHaveBeenCalled();
  });

  it('keeps the button focusable but inert while a restoration runs', async () => {
    stubTransport([survey({ running: true })]);
    const { user } = render();
    await checkNow(user);

    expect(await screen.findByText(`${KEY}.running`)).toBeInTheDocument();
    const restore = screen.getByRole('button', { name: `${KEY}.restore` });
    expect(restore).toHaveAttribute('aria-disabled', 'true');
    expect(restore).not.toBeDisabled();
    restore.focus();
    await user.keyboard('{Enter}');

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(restore).toHaveFocus();
    expect(restoreCalls()).toBe(0);
  });
});
