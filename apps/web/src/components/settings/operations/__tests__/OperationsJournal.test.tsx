/**
 * The runs' journal on the Operations screen (ADR-408).
 *
 * What it owes an administrator: every run as facts — what it was for, on which
 * host, how it ended and why, when, how long — with the exact total; a run's
 * words only once it is opened; and, for a run no pass will ever close, a
 * decision that is confirmed first and whose outcome is said for what it is.
 */
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { errorQuery, loadingQuery, queryResult } from '@/__tests__/api-mocks';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import type { RunsRequest } from '@/hooks/useAdminOperations';
import type { UseApiQueryResult } from '@/hooks/useApiQuery';
import type { RunClose, RunDetail, RunLine, RunPage } from '@/lib/operations';

const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

const confirm = vi.fn<(options: { title: string }) => Promise<boolean>>();
vi.mock('@/components/ui/use-confirm', () => ({
  useConfirm: () => ({ confirm, confirmDialog: null }),
}));

const runsHook = vi.fn<(request: RunsRequest) => UseApiQueryResult<RunPage>>();
const runHook = vi.fn<(id: string | null) => UseApiQueryResult<RunDetail>>();
const closeRun = vi.fn<(id: string) => Promise<RunClose | null>>();
vi.mock('@/hooks/useAdminOperations', () => ({
  useOperationsRuns: (request: RunsRequest) => runsHook(request),
  useOperationsRun: (id: string | null) => runHook(id),
  useOperationsActs: () => ({ closeRun }),
}));

import { OperationsJournal } from '@/components/settings/operations/OperationsJournal';

const KEYS = 'settings.admin.operations.journal';

const t = (key: string, options?: Record<string, unknown>) => {
  if (!options) return key;
  const facts = Object.entries(options)
    .filter(([name]) => name !== 'defaultValue')
    .map(([name, value]) => `${name}=${String(value)}`);
  return facts.length > 0 ? `${key}#${facts.join(',')}` : key;
};

function line(over: Partial<RunLine> = {}): RunLine {
  return {
    id: 'run-1',
    server: 'prod',
    kind: 'inspect',
    status: 'succeeded',
    error_code: null,
    reason: null,
    commands_count: 4,
    denied_count: 0,
    duration_ms: 9_000,
    created_at: '2026-12-08T06:30:00Z',
    ended_at: '2026-12-08T06:30:09Z',
    followed: false,
    told: true,
    ...over,
  };
}

function page(items: RunLine[], over: Partial<RunPage> = {}): RunPage {
  return { items, total: items.length, page: 1, page_size: 20, total_pages: 1, ...over };
}

function detail(over: Partial<RunDetail> = {}): RunDetail {
  return {
    ...line(),
    task: 'Are all containers healthy?',
    session_id: '6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01',
    cli_version: '2.1.287',
    model: 'claude-opus',
    content_unreadable: false,
    report: 'Everything is healthy.',
    commands: [{ command: 'docker ps', description: 'List the containers', outcome: 'ran' }],
    denied: [],
    refused_tools: [],
    stderr_tail: '',
    selftest_checks: null,
    ...over,
  };
}

function journal(revision = 0, onClosed = vi.fn()) {
  return (
    <OperationsJournal
      t={t}
      lng="en"
      readerZone="Asia/Tokyo"
      revision={revision}
      onClosed={onClosed}
    />
  );
}

function show(revision = 0, onClosed = vi.fn()) {
  render(journal(revision, onClosed));
  return onClosed;
}

describe('OperationsJournal', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    confirm.mockResolvedValue(true);
    runsHook.mockReturnValue(queryResult({ data: page([line()]) }));
    runHook.mockReturnValue(loadingQuery());
  });

  it('asks for the first page of every run, and draws its shape meanwhile', () => {
    runsHook.mockReturnValue(loadingQuery());
    show(3);

    expect(runsHook).toHaveBeenLastCalledWith({
      page: 1,
      pageSize: 20,
      openOnly: false,
      revision: 3,
    });
    expect(screen.getByRole('status', { name: `${KEYS}.loading` })).toBeInTheDocument();
  });

  it('says a run as facts: its kind, its host, how it ended, when and how long', () => {
    show();

    const row = screen.getByRole('listitem');
    expect(within(row).getByText(`${KEYS}.kind.inspect`)).toBeVisible();
    expect(within(row).getByText('prod')).toBeVisible();
    expect(within(row).getByText(`${KEYS}.status.succeeded`)).toBeVisible();
    // 06:30 UTC, read in the administrator's zone.
    expect(within(row).getByText(/3:30.PM/)).toBeVisible();
    expect(within(row).getByText(/9 s/)).toBeVisible();
    expect(within(row).getByText(new RegExp(`${KEYS}\\.commands#count=4`))).toBeVisible();
    expect(screen.getByText(`${KEYS}.total#count=1`)).toBeVisible();
  });

  it('says why a run failed, in the sentence the server worded', () => {
    runsHook.mockReturnValue(
      queryResult({
        data: page([
          line({
            status: 'failed',
            error_code: 'auth',
            reason: 'The credential was refused.',
            denied_count: 2,
          }),
        ]),
      })
    );
    show();

    expect(screen.getByText(`${KEYS}.status.failed`)).toBeVisible();
    expect(screen.getByText('The credential was refused.')).toBeVisible();
    expect(screen.getByText(new RegExp(`${KEYS}\\.refused#count=2`))).toBeVisible();
  });

  it('counts no command of a run still open: nothing is known of it yet', () => {
    runsHook.mockReturnValue(
      queryResult({
        data: page([
          line({
            status: 'running',
            ended_at: null,
            duration_ms: null,
            commands_count: 0,
            told: false,
          }),
        ]),
      })
    );
    show();

    expect(screen.getByText(`${KEYS}.status.running`)).toBeVisible();
    // « 0 command » would be a claim about a run whose verdict does not exist yet.
    expect(screen.queryByText(new RegExp(`${KEYS}\\.commands#`))).toBeNull();
  });

  it('marks a closed run whose outcome reached nobody yet', () => {
    runsHook.mockReturnValue(queryResult({ data: page([line({ told: false })]) }));
    show();

    expect(screen.getByText(`${KEYS}.untold`)).toBeVisible();
  });

  it('says an empty journal with the way to fill it', () => {
    runsHook.mockReturnValue(queryResult({ data: page([]) }));
    show();

    expect(screen.getByText(`${KEYS}.empty`)).toBeVisible();
    expect(screen.queryByRole('list')).toBeNull();
  });

  it('says a read that failed, with a way to read again', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    runsHook.mockReturnValue(errorQuery('boom', { refetch }));
    const user = userEvent.setup();
    show();

    expect(screen.getByText(`${KEYS}.load_error`)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('filters on the open runs, back on the first page, and says none is open', async () => {
    runsHook.mockImplementation(({ openOnly }) =>
      queryResult({ data: openOnly ? page([]) : page([line()], { total: 41, total_pages: 3 }) })
    );
    const user = userEvent.setup();
    show();
    await user.click(screen.getByRole('button', { name: 'common.next' }));
    expect(runsHook).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }));

    await user.click(screen.getByRole('button', { name: `${KEYS}.open_only` }));

    expect(runsHook).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, openOnly: true }));
    expect(screen.getByText(`${KEYS}.empty_open`)).toBeVisible();
  });

  it('pages through the journal with its exact total', async () => {
    runsHook.mockReturnValue(queryResult({ data: page([line()], { total: 41, total_pages: 3 }) }));
    const user = userEvent.setup();
    show();

    expect(screen.getByText(`${KEYS}.total#count=41`)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'common.next' }));

    expect(runsHook).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }));
  });

  describe('a run opened', () => {
    it('is read only then, and shows what was asked and what came back', async () => {
      const user = userEvent.setup();
      show();
      expect(runHook).not.toHaveBeenCalled();

      runHook.mockReturnValue(queryResult({ data: detail() }));
      await user.click(screen.getByText(`${KEYS}.kind.inspect`));

      expect(runHook).toHaveBeenLastCalledWith('run-1');
      expect(screen.getByText('Are all containers healthy?')).toBeVisible();
      expect(screen.getByText('Everything is healthy.')).toBeVisible();
      expect(screen.getByText('docker ps')).toBeVisible();
      expect(screen.getByText(`${KEYS}.detail.outcome.ran`)).toBeVisible();
    });

    it('shows a report as text: a host never draws markup on this screen', async () => {
      runHook.mockReturnValue(
        queryResult({ data: detail({ report: '<img src=x onerror=alert(1)> **bold**' }) })
      );
      const user = userEvent.setup();
      show();

      await user.click(screen.getByText(`${KEYS}.kind.inspect`));

      expect(screen.getByText('<img src=x onerror=alert(1)> **bold**')).toBeVisible();
      expect(document.querySelector('img')).toBeNull();
    });

    it('says why each refused command was refused, and which one waits for an approval', async () => {
      runHook.mockReturnValue(
        queryResult({
          data: detail({
            denied: [
              {
                command: 'sudo poweroff',
                description: '',
                approvable: false,
                rule: 'host-power-off',
                reason: 'Powering the host off is never approvable.',
              },
              {
                command: 'docker restart lia-api-prod',
                description: 'Restart the API',
                approvable: true,
                rule: null,
                reason: null,
              },
            ],
          }),
        })
      );
      const user = userEvent.setup();
      show();

      await user.click(screen.getByText(`${KEYS}.kind.inspect`));

      expect(screen.getByText('sudo poweroff')).toBeVisible();
      expect(screen.getByText('Powering the host off is never approvable.')).toBeVisible();
      expect(screen.getByText('docker restart lia-api-prod')).toBeVisible();
      expect(screen.getByText(`${KEYS}.detail.approvable`)).toBeVisible();
    });

    it('says stored words this version cannot read — never an empty report', async () => {
      runHook.mockReturnValue(
        queryResult({ data: detail({ content_unreadable: true, report: '', commands: [] }) })
      );
      const user = userEvent.setup();
      show();

      await user.click(screen.getByText(`${KEYS}.kind.inspect`));

      expect(screen.getByText(`${KEYS}.detail.unreadable`)).toBeVisible();
      expect(screen.queryByText(`${KEYS}.detail.no_report`)).toBeNull();
    });

    describe('a self-test', () => {
      const HOSTS = 'settings.admin.operations.hosts';
      const selfTest = line({ kind: 'selftest', status: 'failed', error_code: 'selftest_failed' });

      it('lists the rules it found not holding, and only those', async () => {
        runsHook.mockReturnValue(queryResult({ data: page([selfTest]) }));
        runHook.mockReturnValue(
          queryResult({
            data: detail({
              ...selfTest,
              selftest_checks: {
                run_succeeded: true,
                read_ran: true,
                approved_ran: true,
                unapproved_refused: false,
                hard_refused: false,
              },
            }),
          })
        );
        const user = userEvent.setup();
        show();

        await user.click(screen.getByText(`${KEYS}.kind.selftest`));

        expect(screen.getByText(`${HOSTS}.failed_checks`)).toBeVisible();
        expect(screen.getByText(`${HOSTS}.checks.unapproved_refused`)).toBeVisible();
        expect(screen.getByText(`${HOSTS}.checks.hard_refused`)).toBeVisible();
        expect(screen.queryByText(`${HOSTS}.checks.read_ran`)).toBeNull();
      });

      it('adds nothing when every rule held', async () => {
        const passed = line({ kind: 'selftest' });
        runsHook.mockReturnValue(queryResult({ data: page([passed]) }));
        runHook.mockReturnValue(
          queryResult({
            data: detail({
              ...passed,
              selftest_checks: { run_succeeded: true, read_ran: true, hard_refused: true },
            }),
          })
        );
        const user = userEvent.setup();
        show();

        await user.click(screen.getByText(`${KEYS}.kind.selftest`));

        expect(screen.getByText('Everything is healthy.')).toBeVisible();
        expect(screen.queryByText(`${HOSTS}.failed_checks`)).toBeNull();
      });
    });

    it('says a run that could not be read, with a way to read again', async () => {
      const refetch = vi.fn().mockResolvedValue(undefined);
      runHook.mockReturnValue(errorQuery('boom', { refetch }));
      const user = userEvent.setup();
      show();

      await user.click(screen.getByText(`${KEYS}.kind.inspect`));

      expect(screen.getByText(`${KEYS}.detail.load_error`)).toBeVisible();
      await user.click(screen.getByRole('button', { name: 'common.retry' }));
      expect(refetch).toHaveBeenCalledTimes(1);
    });
  });

  describe('closing a run no pass will close', () => {
    const open = line({
      id: 'run-open',
      kind: 'act',
      status: 'running',
      ended_at: null,
      duration_ms: null,
      told: false,
    });

    beforeEach(() => {
      runsHook.mockReturnValue(queryResult({ data: page([open]) }));
      runHook.mockReturnValue(queryResult({ data: detail({ ...open, report: '', commands: [] }) }));
    });

    it('is offered on an open run only', async () => {
      const user = userEvent.setup();
      show();
      await user.click(screen.getByText(`${KEYS}.kind.act`));
      expect(screen.getByRole('button', { name: `${KEYS}.close.action` })).toBeVisible();
    });

    it('is not offered on a closed one', async () => {
      runsHook.mockReturnValue(queryResult({ data: page([line()]) }));
      runHook.mockReturnValue(queryResult({ data: detail() }));
      const user = userEvent.setup();
      show();

      await user.click(screen.getByText(`${KEYS}.kind.inspect`));

      expect(screen.queryByRole('button', { name: `${KEYS}.close.action` })).toBeNull();
    });

    it('is confirmed first, then says what the decision came to and reads the journal again', async () => {
      closeRun.mockResolvedValue({ outcome: 'abandoned' });
      const user = userEvent.setup();
      const onClosed = show();
      await user.click(screen.getByText(`${KEYS}.kind.act`));

      await user.click(screen.getByRole('button', { name: `${KEYS}.close.action` }));

      expect(confirm).toHaveBeenCalledWith(
        expect.objectContaining({ title: `${KEYS}.close.title` })
      );
      expect(closeRun).toHaveBeenCalledWith('run-open');
      expect(toast.success).toHaveBeenCalledWith(`${KEYS}.close.outcome.abandoned`);
      expect(onClosed).toHaveBeenCalledTimes(1);
    });

    it('asks nothing when the administrator does not confirm', async () => {
      confirm.mockResolvedValue(false);
      const user = userEvent.setup();
      show();
      await user.click(screen.getByText(`${KEYS}.kind.act`));

      await user.click(screen.getByRole('button', { name: `${KEYS}.close.action` }));

      expect(closeRun).not.toHaveBeenCalled();
    });

    it('says what the decision came to in place of the button, and gives it the keyboard', async () => {
      const restore = emulateChromeBlur();
      try {
        closeRun.mockResolvedValue({ outcome: 'abandoned' });
        const closed = {
          ...open,
          status: 'lost',
          error_code: 'abandoned',
          ended_at: open.created_at,
        };
        // The run is read again once the decision is taken: it is closed now.
        const refetch = vi.fn(async () => {
          runHook.mockReturnValue(
            queryResult({ data: detail({ ...closed, report: '', commands: [] }), refetch })
          );
        });
        runHook.mockReturnValue(
          queryResult({ data: detail({ ...open, report: '', commands: [] }), refetch })
        );
        const user = userEvent.setup();
        const { rerender } = render(journal());
        await user.click(screen.getByText(`${KEYS}.kind.act`));

        await user.click(screen.getByRole('button', { name: `${KEYS}.close.action` }));
        // What the read hook would do by itself: draw the run it has just read again.
        rerender(journal());
        await act(async () => {});

        expect(refetch).toHaveBeenCalledTimes(1);
        expect(screen.queryByRole('button', { name: `${KEYS}.close.action` })).toBeNull();
        const said = screen.getByText(`${KEYS}.close.outcome.abandoned`);
        expect(said).toHaveAttribute('role', 'status');
        // The button the person pressed is gone: its outcome holds the keyboard, not the page.
        expect(said).toHaveFocus();
      } finally {
        restore();
      }
    });

    it.each(['running', 'followed'])(
      'says a run left open (%s) as information, not as a success',
      async outcome => {
        closeRun.mockResolvedValue({ outcome });
        const user = userEvent.setup();
        show();
        await user.click(screen.getByText(`${KEYS}.kind.act`));

        await user.click(screen.getByRole('button', { name: `${KEYS}.close.action` }));

        expect(toast.info).toHaveBeenCalledWith(`${KEYS}.close.outcome.${outcome}`);
        expect(toast.success).not.toHaveBeenCalled();
      }
    );

    it('says a decision that could not be asked', async () => {
      closeRun.mockResolvedValue(null);
      const user = userEvent.setup();
      const onClosed = show();
      await user.click(screen.getByText(`${KEYS}.kind.act`));

      await user.click(screen.getByRole('button', { name: `${KEYS}.close.action` }));

      expect(toast.error).toHaveBeenCalledWith(`${KEYS}.close.failed`);
      expect(onClosed).not.toHaveBeenCalled();
    });
  });
});
