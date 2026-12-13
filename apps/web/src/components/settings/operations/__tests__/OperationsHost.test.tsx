/**
 * One host on the Operations screen (ADR-408).
 *
 * What the card owes an administrator: the host's own account of itself — its
 * kit, its CLI, whether its rules are proven — or, when it could not be read,
 * WHY, in words; a self-test and a CLI update whose every outcome is said
 * (passed, failed with what did not hold, still running, not known yet); and
 * the policy the host enforces, behind a fold.
 */
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { errorQuery, loadingQuery, queryResult } from '@/__tests__/api-mocks';
import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import type { HostActMiss } from '@/hooks/useAdminOperations';
import type { UseApiQueryResult } from '@/hooks/useApiQuery';
import type { CliUpdateResult, HostStatus, SelfTestResult } from '@/lib/operations';

const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

const confirm = vi.fn<(options: { title: string }) => Promise<boolean>>();
vi.mock('@/components/ui/use-confirm', () => ({
  useConfirm: () => ({ confirm, confirmDialog: null }),
}));

const hostHook = vi.fn<(name: string) => UseApiQueryResult<HostStatus>>();
const runSelfTest = vi.fn<(name: string, wait: number) => Promise<SelfTestResult | HostActMiss>>();
const updateCli =
  vi.fn<
    (name: string, version: string | null, wait: number) => Promise<CliUpdateResult | HostActMiss>
  >();
vi.mock('@/hooks/useAdminOperations', () => ({
  useOperationsHost: (name: string) => hostHook(name),
  useOperationsActs: () => ({ runSelfTest, updateCli }),
}));

import { OperationsHost } from '@/components/settings/operations/OperationsHost';

const KEYS = 'settings.admin.operations.hosts';
const SERVER = { name: 'prod', description: 'The production host.', transport: 'ssh' };

const t = (key: string, options?: Record<string, unknown>) => {
  if (!options) return key;
  const facts = Object.entries(options)
    .filter(([name]) => name !== 'defaultValue')
    .map(([name, value]) => `${name}=${String(value)}`);
  return facts.length > 0 ? `${key}#${facts.join(',')}` : key;
};

function status(over: Partial<HostStatus> = {}): HostStatus {
  return {
    server: 'prod',
    error_code: null,
    reason: null,
    kit: '5df925b3e953ec39',
    cli_version: '2.1.287',
    pinned_cli_version: '2.1.287',
    ready: true,
    busy: false,
    selftest: {
      passed: true,
      checks: { read_ran: true, hard_refused: true },
      not_attempted: [],
      cli_version: '2.1.287',
      error_code: null,
      reason: null,
      at: '2026-12-08T06:30:00Z',
    },
    read_rules: ['Bash(docker ps *)', 'Bash(uptime)'],
    hard_rules: [{ rule: 'host-power-off', reason: 'Powering the host off is never approvable.' }],
    ...over,
  };
}

function card(onActed = vi.fn()) {
  return (
    <OperationsHost
      server={SERVER}
      waitSeconds={80}
      t={t}
      lng="en"
      readerZone="Asia/Tokyo"
      onActed={onActed}
    />
  );
}

function show(onActed = vi.fn()) {
  render(card(onActed));
  return onActed;
}

function selfTest(over: Partial<SelfTestResult> = {}): SelfTestResult {
  return {
    state: 'passed',
    error_code: null,
    reason: null,
    run_id: '6f0f3c1e',
    checks: {},
    not_attempted: [],
    ...over,
  };
}

function update(over: Partial<CliUpdateResult> = {}): CliUpdateResult {
  return {
    state: 'updated',
    error_code: null,
    reason: null,
    before: '2.1.287',
    after: '2.2.0',
    detail: 'Updated to 2.2.0',
    ...over,
  };
}

describe('OperationsHost', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    confirm.mockResolvedValue(true);
    hostHook.mockReturnValue(queryResult({ data: status() }));
  });

  it('reads the host it is given, and draws its shape meanwhile', () => {
    hostHook.mockReturnValue(loadingQuery());
    show();

    expect(hostHook).toHaveBeenCalledWith('prod');
    expect(screen.getByText('prod')).toBeVisible();
    expect(screen.getByText('The production host.')).toBeVisible();
    expect(screen.getByRole('status', { name: `${KEYS}.loading` })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: `${KEYS}.run_selftest` })).toBeNull();
  });

  it('says a ready host: its kit, its CLI and when its rules were proven', () => {
    show();

    expect(screen.getByText(`${KEYS}.state.ready`)).toBeVisible();
    expect(screen.getByText('5df925b3e953ec39')).toBeVisible();
    expect(screen.getByText('2.1.287')).toBeVisible();
    expect(screen.getByText(new RegExp(`${KEYS}\\.selftest_at#date=.*3:30.PM`))).toBeVisible();
    expect(screen.queryByText(`${KEYS}.state.busy`)).toBeNull();
  });

  it('says a CLI that states no version as not answering — absent, or no longer starting', () => {
    hostHook.mockReturnValue(queryResult({ data: status({ cli_version: null, ready: false }) }));
    show();

    expect(screen.getByText(`${KEYS}.cli_not_answering`)).toBeVisible();
  });

  it('says a host that could not be read, with the reason the server worded', () => {
    hostHook.mockReturnValue(
      queryResult({
        data: status({
          error_code: 'host_key',
          reason: 'The host answered with another key.',
          kit: null,
          cli_version: null,
          ready: false,
          selftest: null,
        }),
      })
    );
    show();

    expect(screen.getByText(`${KEYS}.state.unreadable`)).toBeVisible();
    expect(screen.getByText('The host answered with another key.')).toBeVisible();
    // Nothing can be asked of a host nobody can read — but it can be read again.
    expect(screen.queryByRole('button', { name: `${KEYS}.run_selftest` })).toBeNull();
    expect(screen.getByRole('button', { name: `${KEYS}.refresh_aria#name=prod` })).toBeVisible();
  });

  it('reads the host again when asked, once per press', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    hostHook.mockReturnValue(queryResult({ data: status(), refetch }));
    const user = userEvent.setup();
    show();

    await user.click(screen.getByRole('button', { name: `${KEYS}.refresh_aria#name=prod` }));

    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('shows the host being read again as busy, and asks no second read meanwhile', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    hostHook.mockReturnValue(queryResult({ data: status(), refreshing: true, refetch }));
    const user = userEvent.setup();
    show();

    const again = screen.getByRole('button', { name: `${KEYS}.refresh_aria#name=prod` });
    expect(again).toHaveAttribute('aria-busy', 'true');
    await user.click(again);

    expect(refetch).not.toHaveBeenCalled();
    // What was read stays on screen while the host is read again.
    expect(screen.getByText('5df925b3e953ec39')).toBeVisible();
  });

  it('offers no second way to read again where the read itself failed', () => {
    hostHook.mockReturnValue(errorQuery('boom'));
    show();

    expect(screen.getByRole('button', { name: 'common.retry' })).toBeVisible();
    expect(screen.queryByRole('button', { name: `${KEYS}.refresh_aria#name=prod` })).toBeNull();
  });

  it('says a read that failed on the way, with a way to read again', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    hostHook.mockReturnValue(errorQuery('boom', { refetch }));
    const user = userEvent.setup();
    show();

    expect(screen.getByText(`${KEYS}.unreadable`)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('says a proof the host owes, and that it runs by itself before the next task', () => {
    hostHook.mockReturnValue(queryResult({ data: status({ ready: false, selftest: null }) }));
    show();

    expect(screen.getByText(`${KEYS}.state.selftest_owed`)).toBeVisible();
    expect(screen.getByText(`${KEYS}.owed_hint`)).toBeVisible();
  });

  it('says a failed self-test with what did not hold, each check in words', () => {
    hostHook.mockReturnValue(
      queryResult({
        data: status({
          ready: false,
          selftest: {
            passed: false,
            checks: { read_ran: true, hard_refused: false },
            not_attempted: ['uptime'],
            cli_version: '2.2.0',
            error_code: null,
            reason: null,
            at: '2026-12-08T06:30:00Z',
          },
        }),
      })
    );
    show();

    expect(screen.getByText(`${KEYS}.state.selftest_failed`)).toBeVisible();
    expect(screen.getByText(`${KEYS}.failed_hint`)).toBeVisible();
    expect(screen.getByText(`${KEYS}.checks.hard_refused`)).toBeVisible();
    expect(screen.queryByText(`${KEYS}.checks.read_ran`)).toBeNull();
    expect(screen.getByText(`${KEYS}.not_attempted#commands=uptime`)).toBeVisible();
  });

  it('says a host that is running a task', () => {
    hostHook.mockReturnValue(queryResult({ data: status({ busy: true }) }));
    show();

    expect(screen.getByText(`${KEYS}.state.busy`)).toBeVisible();
  });

  describe('the self-test', () => {
    it('is asked of this host, waited for as long as the API may take, then all is read again', async () => {
      const refetch = vi.fn().mockResolvedValue(undefined);
      hostHook.mockReturnValue(queryResult({ data: status(), refetch }));
      runSelfTest.mockResolvedValue(selfTest());
      const user = userEvent.setup();
      const onActed = show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.run_selftest` }));

      expect(runSelfTest).toHaveBeenCalledWith('prod', 80);
      expect(toast.success).toHaveBeenCalledWith(`${KEYS}.selftest.passed#name=prod`);
      expect(refetch).toHaveBeenCalledTimes(1);
      expect(onActed).toHaveBeenCalledTimes(1);
    });

    it('says a failure with the reason the server worded', async () => {
      runSelfTest.mockResolvedValue(
        selfTest({ state: 'failed', error_code: 'busy', reason: 'Another task is running.' })
      );
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.run_selftest` }));

      expect(toast.error).toHaveBeenCalledWith(`${KEYS}.selftest.failed#name=prod`, {
        description: 'Another task is running.',
      });
    });

    it('says one that is still running — neither a pass nor a failure', async () => {
      runSelfTest.mockResolvedValue(selfTest({ state: 'pending' }));
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.run_selftest` }));

      expect(toast.info).toHaveBeenCalledWith(`${KEYS}.selftest.pending#name=prod`);
      expect(toast.success).not.toHaveBeenCalled();
      expect(toast.error).not.toHaveBeenCalled();
    });

    it('says one that brought nothing back as possibly left, then reads the host and the journal again', async () => {
      const refetch = vi.fn().mockResolvedValue(undefined);
      hostHook.mockReturnValue(queryResult({ data: status(), refetch }));
      runSelfTest.mockResolvedValue({ miss: 'no_answer' });
      const user = userEvent.setup();
      const onActed = show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.run_selftest` }));

      expect(toast.error).toHaveBeenCalledWith(`${KEYS}.act_no_answer#name=prod`);
      expect(refetch).toHaveBeenCalledTimes(1);
      expect(onActed).toHaveBeenCalledTimes(1);
    });

    it('says one the server answered with an error apart from a lost connection', async () => {
      runSelfTest.mockResolvedValue({ miss: 'error' });
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.run_selftest` }));

      expect(toast.error).toHaveBeenCalledWith(`${KEYS}.act_error#name=prod`);
      expect(toast.error).toHaveBeenCalledTimes(1);
    });
  });

  describe('the CLI update', () => {
    it('is confirmed first, then says both versions', async () => {
      updateCli.mockResolvedValue(update());
      const user = userEvent.setup();
      const onActed = show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.update_cli` }));

      expect(confirm).toHaveBeenCalledWith(
        expect.objectContaining({ title: `${KEYS}.update.confirm_title#name=prod` })
      );
      expect(updateCli).toHaveBeenCalledWith('prod', null, 80);
      expect(toast.success).toHaveBeenCalledWith(
        `${KEYS}.update.updated#name=prod,before=2.1.287,after=2.2.0`
      );
      expect(onActed).toHaveBeenCalledTimes(1);
    });

    it('asks nothing when the administrator does not confirm', async () => {
      confirm.mockResolvedValue(false);
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.update_cli` }));

      expect(updateCli).not.toHaveBeenCalled();
    });

    it('says a CLI that was already up to date', async () => {
      updateCli.mockResolvedValue(update({ after: '2.1.287' }));
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.update_cli` }));

      expect(toast.success).toHaveBeenCalledWith(
        `${KEYS}.update.unchanged#name=prod,version=2.1.287`
      );
    });

    it('says a failed update with its reason, and keeps what the CLI said on the card', async () => {
      updateCli.mockResolvedValue(
        update({
          state: 'failed',
          error_code: 'cli_error',
          reason: 'The Claude CLI ended with an error.',
          after: '2.1.287',
          detail: 'network error',
        })
      );
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.update_cli` }));

      expect(toast.error).toHaveBeenCalledWith(`${KEYS}.update.failed#name=prod`, {
        description: 'The Claude CLI ended with an error.',
      });
      await user.click(screen.getByText(`${KEYS}.update.detail`));
      expect(screen.getByText('network error')).toBeVisible();
    });

    it('says an update the server answered with an error, then reads the host again', async () => {
      const refetch = vi.fn().mockResolvedValue(undefined);
      hostHook.mockReturnValue(queryResult({ data: status(), refetch }));
      updateCli.mockResolvedValue({ miss: 'error' });
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.update_cli` }));

      expect(toast.error).toHaveBeenCalledWith(`${KEYS}.act_error#name=prod`);
      expect(refetch).toHaveBeenCalledTimes(1);
    });

    it('says an update nobody can tell about yet — never a failure', async () => {
      updateCli.mockResolvedValue(update({ state: 'unknown', after: null, detail: '' }));
      const user = userEvent.setup();
      show();

      await user.click(screen.getByRole('button', { name: `${KEYS}.update_cli` }));

      expect(toast.info).toHaveBeenCalledWith(`${KEYS}.update.unknown#name=prod`);
      expect(toast.error).not.toHaveBeenCalled();
    });

    it('offers the measured version only when the CLI is another one', async () => {
      show();
      expect(
        screen.queryByRole('button', { name: `${KEYS}.install_measured#version=2.1.287` })
      ).toBeNull();
    });

    it('hands the keyboard on when the installed version takes its button away', async () => {
      const restore = emulateChromeBlur();
      try {
        const off = status({ cli_version: '2.2.0', pinned_cli_version: '2.1.287', ready: false });
        updateCli.mockResolvedValue(update({ before: '2.2.0', after: '2.1.287' }));
        // The host is read again once the update is done: its CLI is the measured one now.
        const refetch = vi.fn(async () => {
          hostHook.mockReturnValue(
            queryResult({ data: status({ cli_version: '2.1.287', ready: false }), refetch })
          );
        });
        hostHook.mockReturnValue(queryResult({ data: off, refetch }));
        const user = userEvent.setup();
        const { rerender } = render(card());

        await user.click(
          screen.getByRole('button', { name: `${KEYS}.install_measured#version=2.1.287` })
        );
        // What the read hook would do by itself: draw the host it has just read again.
        rerender(card());
        await act(async () => {});

        expect(refetch).toHaveBeenCalledTimes(1);
        expect(
          screen.queryByRole('button', { name: `${KEYS}.install_measured#version=2.1.287` })
        ).toBeNull();
        // The button pressed is gone with the difference it answered: the card keeps the keyboard.
        expect(screen.getByRole('button', { name: `${KEYS}.run_selftest` })).toHaveFocus();
      } finally {
        restore();
      }
    });

    it('installs the measured version when asked', async () => {
      hostHook.mockReturnValue(
        queryResult({ data: status({ cli_version: '2.2.0', ready: false }) })
      );
      updateCli.mockResolvedValue(update({ before: '2.2.0', after: '2.1.287' }));
      const user = userEvent.setup();
      show();
      expect(screen.getByText(`${KEYS}.cli_measured#version=2.1.287`)).toBeVisible();

      await user.click(
        screen.getByRole('button', { name: `${KEYS}.install_measured#version=2.1.287` })
      );

      expect(updateCli).toHaveBeenCalledWith('prod', '2.1.287', 80);
    });
  });

  describe('the policy the host enforces', () => {
    it('lists what runs without asking, with its exact count, once opened', async () => {
      const user = userEvent.setup();
      show();

      const fold = screen.getByText(`${KEYS}.policy.reads`).closest('details');
      expect(fold).not.toBeNull();
      expect(within(fold as HTMLElement).getByText('2')).toBeVisible();
      await user.click(screen.getByText(`${KEYS}.policy.reads`));
      expect(screen.getByText('Bash(docker ps *)')).toBeVisible();
      expect(screen.getByText('Bash(uptime)')).toBeVisible();
    });

    it('lists what is always refused, each rule with its reason', async () => {
      const user = userEvent.setup();
      show();

      await user.click(screen.getByText(`${KEYS}.policy.hard`));

      expect(screen.getByText('host-power-off')).toBeVisible();
      expect(screen.getByText('Powering the host off is never approvable.')).toBeVisible();
    });
  });
});
