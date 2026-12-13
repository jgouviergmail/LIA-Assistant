/**
 * Admin screen — Operations (ADR-408), hermetic.
 *
 * /auth/me returns a superuser, the operations API is mocked as the server
 * answers it, every other API call dies on the catch-all. Proves in a real
 * browser with the real locales that:
 *  - the credential's state, each host's own account of itself and the runs'
 *    journal are read, an instant in the ACCOUNT's zone, the journal's total
 *    exact; a phone reads it with no horizontal scroll, and the screen passes axe;
 *  - a run is opened on its words, drawn as text;
 *  - a self-test asked from the screen says what it came to, and the host and
 *    the journal are read again in place;
 *  - an open run is closed only after a confirmation, and the outcome is said
 *    where its button stood, holding the keyboard the button held;
 *  - a credential is checked before the server is asked, sent once, and the
 *    typed value leaves the page with the form — the keyboard going into the
 *    form that replaces the button pressed, then back to the button;
 *  - a deployment with operations switched off says so, never an error.
 */
import type { Route } from '@playwright/test';

import { test, expect, type MockRoute } from '../fixtures';
import { scanPage } from '../a11y/scan';
import { keepShot } from '../fixtures/evidence';
import { expectNoOverflow } from './overflow-report';

const SECTION = '#settings-section-admin-operations';
const API = '**/api/v1/admin/devops';

const RUN_DONE = '11111111-1111-4111-8111-111111111111';
const RUN_OPEN = '22222222-2222-4222-8222-222222222222';
const RUN_FAILED = '33333333-3333-4333-8333-333333333333';

const RULE = { min_chars: 16, max_chars: 4096, pattern: '[A-Za-z0-9._~+/=-]+' };

/** Twenty characters a host's kit carries — a made-up value, no credential. */
const TYPED_VALUE = 'e2e-made-up-value-01';

interface Scene {
  credential: Record<string, unknown>;
  /** Whether `staging` passed its self-test on the installed kit and CLI. */
  stagingReady: boolean;
  /** Where the open run stands. */
  openRunStatus: 'running' | 'lost';
  calls: {
    host: Record<string, number>;
    runs: number;
    put: unknown[];
    selftest: number;
    close: number;
  };
}

function scene(): Scene {
  return {
    credential: {
      configured: true,
      kind: 'oauth_token',
      source: 'database',
      usable: true,
      // 23:30 UTC on the 7th: the 8th, 12:30, in Auckland.
      updated_at: '2026-12-07T23:30:00Z',
    },
    stagingReady: false,
    openRunStatus: 'running',
    calls: { host: {}, runs: 0, put: [], selftest: 0, close: 0 },
  };
}

function overview(state: Scene): Record<string, unknown> {
  const open = state.openRunStatus === 'running' ? 1 : 0;
  return {
    servers: [
      { name: 'prod', description: 'The production host', transport: 'ssh' },
      { name: 'staging', description: '', transport: 'ssh' },
    ],
    declaration_defect: null,
    defect_fields: [],
    credential: state.credential,
    credential_rule: RULE,
    waiting: { open, oldest_open_seconds: open === 1 ? 312 : 0, untold: 1 },
    host_act_wait_seconds: 60,
  };
}

const POLICY = {
  read_rules: ['docker ps', 'docker logs', 'journalctl', 'df'],
  hard_rules: [
    {
      rule: 'data-volume-destroy',
      reason: "Removing Docker volumes destroys the instance's data.",
    },
    {
      rule: 'secret-read',
      reason: 'This would read secrets: environment files, keys or credentials.',
    },
  ],
};

function host(name: string, state: Scene): Record<string, unknown> {
  const base = {
    server: name,
    error_code: null,
    reason: null,
    kit: 'a1b2c3d4e5f6',
    cli_version: '2.1.4',
    pinned_cli_version: '2.1.4',
    busy: false,
    ...POLICY,
  };
  if (name === 'prod' || state.stagingReady) {
    return {
      ...base,
      ready: true,
      selftest: {
        passed: true,
        checks: {
          run_succeeded: true,
          read_ran: true,
          approved_ran: true,
          unapproved_refused: true,
          hard_refused: true,
        },
        not_attempted: [],
        cli_version: '2.1.4',
        error_code: null,
        reason: null,
        at: '2026-12-07T23:30:00Z',
      },
    };
  }
  return { ...base, ready: false, selftest: null };
}

function runLines(state: Scene): Record<string, unknown>[] {
  return [
    {
      id: RUN_OPEN,
      server: 'prod',
      kind: 'act',
      status: state.openRunStatus,
      error_code: state.openRunStatus === 'lost' ? 'abandoned' : null,
      reason: state.openRunStatus === 'lost' ? 'An administrator closed this run.' : null,
      commands_count: 0,
      denied_count: 0,
      duration_ms: null,
      created_at: '2026-12-08T09:10:00Z',
      ended_at: state.openRunStatus === 'lost' ? '2026-12-08T09:20:00Z' : null,
      followed: false,
      told: state.openRunStatus === 'lost',
    },
    {
      id: RUN_DONE,
      server: 'prod',
      kind: 'inspect',
      status: 'succeeded',
      error_code: null,
      reason: null,
      commands_count: 3,
      denied_count: 1,
      duration_ms: 42_000,
      created_at: '2026-12-07T23:30:00Z',
      ended_at: '2026-12-07T23:31:00Z',
      followed: false,
      told: true,
    },
    {
      id: RUN_FAILED,
      server: 'staging',
      kind: 'inspect',
      status: 'failed',
      error_code: 'host_unreachable',
      reason: 'The host could not be reached.',
      commands_count: 0,
      denied_count: 0,
      duration_ms: null,
      created_at: '2026-12-07T20:00:00Z',
      ended_at: '2026-12-07T20:00:05Z',
      followed: false,
      told: false,
    },
  ];
}

function runDetail(state: Scene, id: string): Record<string, unknown> {
  const line = runLines(state).find(run => run.id === id);
  if (line === undefined) throw new Error(`no such run in the scene: ${id}`);
  const words =
    id === RUN_DONE
      ? {
          task: 'Check that every container is up and that the disk is not full.',
          report: 'Every container is up.\n<b>Disk</b> / is at 61 %.',
          commands: [
            {
              command: 'docker ps --format "{{.Names}}"',
              description: 'List the containers',
              outcome: 'ran',
            },
            { command: 'df -h /', description: 'Read the disk usage', outcome: 'ran' },
            { command: 'docker restart lia-api', description: '', outcome: 'refused' },
          ],
          denied: [
            {
              command: 'docker restart lia-api',
              description: '',
              approvable: true,
              rule: null,
              reason: null,
            },
          ],
        }
      : { task: 'Restart the API container.', report: '', commands: [], denied: [] };
  return {
    ...line,
    session_id: null,
    cli_version: '2.1.4',
    model: null,
    content_unreadable: false,
    refused_tools: [],
    stderr_tail: '',
    selftest_checks: null,
    ...words,
  };
}

async function answer(route: Route, body: unknown, status = 200): Promise<void> {
  await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
}

function routes(state: Scene): MockRoute[] {
  return [
    { url: API, method: 'GET', handler: route => answer(route, overview(state)) },
    {
      url: /\/api\/v1\/admin\/devops\/servers\/(prod|staging)$/,
      method: 'GET',
      handler: async route => {
        const name = route.request().url().endsWith('/prod') ? 'prod' : 'staging';
        state.calls.host[name] = (state.calls.host[name] ?? 0) + 1;
        await answer(route, host(name, state));
      },
    },
    {
      url: /\/api\/v1\/admin\/devops\/runs\?/,
      method: 'GET',
      handler: async route => {
        state.calls.runs += 1;
        const openOnly = new URL(route.request().url()).searchParams.get('open_only') === 'true';
        const every = runLines(state);
        const items = openOnly
          ? every.filter(run => run.status === 'starting' || run.status === 'running')
          : every;
        // 23 runs in the journal, of which this page shows three: the total is the journal's.
        const total = openOnly ? items.length : 23;
        await answer(route, {
          items,
          total,
          page: 1,
          page_size: 20,
          total_pages: openOnly ? 1 : 2,
        });
      },
    },
    {
      url: /\/api\/v1\/admin\/devops\/runs\/[0-9a-f-]{36}$/,
      method: 'GET',
      handler: route => answer(route, runDetail(state, route.request().url().slice(-36))),
    },
    {
      url: `${API}/servers/staging/selftest`,
      method: 'POST',
      handler: async route => {
        state.calls.selftest += 1;
        state.stagingReady = true;
        await answer(route, {
          state: 'passed',
          error_code: null,
          reason: null,
          run_id: '44444444-4444-4444-8444-444444444444',
          checks: {
            run_succeeded: true,
            read_ran: true,
            approved_ran: true,
            unapproved_refused: true,
            hard_refused: true,
          },
          not_attempted: [],
        });
      },
    },
    {
      url: `${API}/runs/${RUN_OPEN}/close`,
      method: 'POST',
      handler: async route => {
        state.calls.close += 1;
        state.openRunStatus = 'lost';
        await answer(route, { outcome: 'abandoned' });
      },
    },
    {
      url: `${API}/credential`,
      method: 'PUT',
      handler: async route => {
        const sent: unknown = route.request().postDataJSON();
        state.calls.put.push(sent);
        state.credential = {
          configured: true,
          kind: 'api_key',
          source: 'database',
          usable: true,
          updated_at: '2026-12-08T10:00:00Z',
        };
        await answer(route, state.credential);
      },
    },
  ];
}

test.describe('admin operations (superuser)', () => {
  test('reads the credential, the hosts and the journal, on a desk and on a phone', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const state = scene();
    await authenticate({ is_superuser: true, timezone: 'Pacific/Auckland' });
    await mockApi(routes(state));

    await page.goto('/fr/dashboard/settings?section=admin-operations');

    const section = page.locator(SECTION);
    await expect(section.getByText('Défini ici')).toBeVisible();
    await expect(section.getByText("Jeton d'abonnement")).toBeVisible();
    // The account's zone, never the browser's nor UTC: the 7th at 23:30 UTC is the 8th there.
    await expect(section.getByText(/défini le 08\/12\/2026.12:30/)).toBeVisible();
    await expect(section.getByText('1 exécution ouverte')).toBeVisible();
    await expect(section.getByText('la plus ancienne depuis 5 min 12 s')).toBeVisible();
    await expect(section.getByText('1 résultat pas encore annoncé')).toBeVisible();

    const hosts = section.getByRole('list', { name: 'Hôtes' });
    const prod = hosts.locator('> li').filter({ hasText: 'The production host' });
    const staging = hosts.locator('> li').filter({ hasText: 'staging' });
    await expect(prod.getByText('Prêt', { exact: true })).toBeVisible();
    await expect(prod.getByText('a1b2c3d4e5f6')).toBeVisible();
    await expect(prod.getByText(/Auto-test réussi le 08\/12\/2026.12:30/)).toBeVisible();
    await expect(staging.getByText('Auto-test dû', { exact: true })).toBeVisible();
    await expect(staging.getByText(/ne sont pas encore prouvées/)).toBeVisible();

    // The policy is consulted, not scanned: folded, its count on the toggle.
    await expect(prod.getByText('docker logs')).toHaveCount(0);
    // Each toggle names its group, then says what it means: the title alone, exactly.
    await prod.getByText("S'exécute sans demander", { exact: true }).click();
    await expect(prod.getByText('docker logs')).toBeVisible();
    await prod.getByText('Toujours refusé', { exact: true }).click();
    await expect(
      prod.getByText("Removing Docker volumes destroys the instance's data.")
    ).toBeVisible();

    // The journal: the exact total of what the page is taken from, never the page's own count.
    await expect(section.getByText('23 exécutions')).toBeVisible();
    const done = section.locator('details').filter({ hasText: '3 commandes' });
    await expect(done.getByText('Réussie', { exact: true })).toBeVisible();
    await expect(done.getByText('42 s')).toBeVisible();
    await expect(done.getByText('1 refusée')).toBeVisible();
    const failed = section.locator('details').filter({ hasText: 'The host could not be reached.' });
    await expect(failed.getByText('Échouée', { exact: true })).toBeVisible();
    await expect(failed.getByText('Résultat pas encore annoncé')).toBeVisible();

    // A run's words are read once it is opened, and drawn as text: a tag is characters.
    await done.locator('> summary').click();
    await expect(done.getByText('Check that every container is up')).toBeVisible();
    await expect(done.getByText('<b>Disk</b> / is at 61 %.')).toBeVisible();
    await expect(done.locator('pre b')).toHaveCount(0);
    await expect(done.getByText('df -h /')).toBeVisible();
    await expect(done.getByText(/En attente d'un accord/)).toBeVisible();
    await keepShot(page, 'admin-operations-1280.png', { fullPage: true });

    const scan = await scanPage(page, testInfo, 'settings (operations)', SECTION);
    expect(scan.blocking, `axe violations, operations:\n${scan.summary}`).toHaveLength(0);

    await page.setViewportSize({ width: 390, height: 844 });
    await expect(prod.getByText('Prêt', { exact: true })).toBeVisible();
    await expectNoOverflow(page, 'operations @390px');
    await keepShot(page, 'admin-operations-390.png', { fullPage: true });
  });

  test('a self-test asked from the screen says what it came to and the host is read again', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const state = scene();
    await authenticate({ is_superuser: true });
    await mockApi(routes(state));

    await page.goto('/en/dashboard/settings?section=admin-operations');

    const hosts = page.locator(SECTION).getByRole('list', { name: 'Hosts' });
    const staging = hosts.locator('> li').filter({ hasText: 'staging' });
    await expect(staging.getByText('Self-test owed', { exact: true })).toBeVisible();
    const runsBefore = state.calls.runs;

    // By the keyboard: the button is reached and pressed, and keeps the focus while it works.
    const button = staging.getByRole('button', { name: 'Run the self-test' });
    await button.focus();
    await page.keyboard.press('Enter');

    await expect(page.getByText('Self-test passed on staging.')).toBeVisible();
    await expect(staging.getByText('Ready', { exact: true })).toBeVisible();
    await expect(staging.getByText('Self-test owed', { exact: true })).toHaveCount(0);
    expect(state.calls.selftest).toBe(1);
    expect(state.calls.host.staging).toBeGreaterThanOrEqual(2);
    // Its run was added to the journal: the page is read again, in place.
    await expect.poll(() => state.calls.runs).toBeGreaterThan(runsBefore);
    await expect(button).toBeFocused();
  });

  test('an open run is closed only after a confirmation, and the outcome is said', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const state = scene();
    await authenticate({ is_superuser: true });
    await mockApi(routes(state));

    await page.goto('/en/dashboard/settings?section=admin-operations');

    const section = page.locator(SECTION);
    await expect(section.getByText('1 run open')).toBeVisible();
    await section.locator('details').filter({ hasText: 'Running' }).locator('> summary').click();
    // By what it was asked: its state is about to change under this very locator.
    const run = section.locator('details').filter({ hasText: 'Restart the API container.' });
    await expect(run).toBeVisible();

    await run.getByRole('button', { name: 'Close this run' }).click();
    const dialog = page.getByRole('alertdialog').or(page.getByRole('dialog'));
    await expect(dialog.getByText('Close this run?')).toBeVisible();
    // Declined: nothing is asked of the server.
    await dialog.getByRole('button', { name: 'Cancel' }).click();
    await expect(dialog).toHaveCount(0);
    expect(state.calls.close).toBe(0);

    await run.getByRole('button', { name: 'Close this run' }).click();
    await dialog.getByRole('button', { name: 'Close this run' }).click();

    // The outcome is said where the button stood, and holds the keyboard the button held:
    // the control the person pressed is gone, the page did not take the focus.
    const said = run.getByRole('status').filter({ hasText: 'Closed without a result.' });
    await expect(said).toBeVisible();
    await expect(said).toBeFocused();
    expect(state.calls.close).toBe(1);
    await expect(run.getByRole('button', { name: 'Close this run' })).toHaveCount(0);
    await expect(run.getByText('No result', { exact: true })).toBeVisible();
    await expect(run.getByText('An administrator closed this run.')).toBeVisible();
    // What counted the open runs was read again.
    await expect(section.getByText('1 run open')).toHaveCount(0);

    await section.getByRole('button', { name: 'Open only' }).click();
    await expect(section.getByText('No run is open.')).toBeVisible();
  });

  test('a credential is checked before the server is asked, sent once, and forgotten', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const state = scene();
    await authenticate({ is_superuser: true });
    await mockApi(routes(state));

    await page.goto('/en/dashboard/settings?section=admin-operations');

    const section = page.locator(SECTION);
    // By the keyboard: the button pressed leaves, and the form drawn in its place takes it.
    await section.getByRole('button', { name: 'Replace' }).focus();
    await page.keyboard.press('Enter');
    await expect(section.getByLabel('Type')).toBeFocused();
    const field = section.getByLabel('Credential', { exact: true });
    await expect(field).toHaveAttribute('type', 'password');
    // Where a credential of the chosen kind comes from: the vendor's own page, in the
    // page's language and in a tab of its own; what to do is read with the field.
    const tokenPage = section.getByRole('link', {
      name: 'How to get a subscription token (Claude Code documentation)',
    });
    await expect(tokenPage).toHaveAttribute(
      'href',
      'https://code.claude.com/docs/en/authentication'
    );
    await expect(tokenPage).toHaveAttribute('target', '_blank');
    await expect(field).toHaveAccessibleDescription(/claude setup-token/);

    await field.fill('too short');
    await section.getByRole('button', { name: 'Save' }).click();
    await expect(
      section.getByText('Too short: a credential holds at least 16 characters.')
    ).toBeVisible();
    await field.fill('sixteen chars with spaces');
    await section.getByRole('button', { name: 'Save' }).click();
    await expect(section.getByText(/a character a host cannot carry/)).toBeVisible();
    expect(state.calls.put).toHaveLength(0);

    await section.getByLabel('Type').selectOption('api_key');
    await expect(
      section.getByRole('link', { name: 'How to create an API key (Claude documentation)' })
    ).toHaveAttribute('href', 'https://platform.claude.com/docs/en/get-api-key');
    await expect(tokenPage).toHaveCount(0);
    await field.fill(`  ${TYPED_VALUE}  `);
    await section.getByRole('button', { name: 'Save' }).click();

    await expect(page.getByText('Credential saved.')).toBeVisible();
    expect(state.calls.put).toEqual([{ kind: 'api_key', value: TYPED_VALUE }]);
    await expect(section.getByText('API key')).toBeVisible();
    // The form left with what was typed: no field of the page holds the value —
    // and the button drawn in its place holds the keyboard.
    await expect(section.getByLabel('Credential', { exact: true })).toHaveCount(0);
    await expect(section.getByRole('button', { name: 'Replace' })).toBeFocused();
    const kept = await page.evaluate(
      value =>
        [...document.querySelectorAll('input, textarea')].some(element =>
          (element as HTMLInputElement).value.includes(value)
        ) || document.body.innerText.includes(value),
      TYPED_VALUE
    );
    expect(kept).toBe(false);
  });

  test('operations switched off is said, never drawn as a failure', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ is_superuser: true });
    await mockApi([{ url: API, method: 'GET', status: 404, json: { detail: 'Not Found' } }]);

    await page.goto('/en/dashboard/settings?section=admin-operations');

    const section = page.locator(SECTION);
    await expect(
      section.getByText('Operations are switched off on this deployment (DEVOPS_ENABLED).')
    ).toBeVisible();
    await expect(section.getByRole('button', { name: 'Retry' })).toHaveCount(0);
  });
});
