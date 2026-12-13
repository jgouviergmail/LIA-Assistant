/**
 * Admin screen — the jobs' agenda (ADR-046 amendment 2026-12-04), hermetic.
 *
 * /auth/me returns a superuser, the agenda is mocked as the scheduler's leader
 * publishes it, every other API call dies on the catch-all. Proves in a real
 * browser with the real locales that:
 *  - every job is listed by its label, soonest first, with its cadence in words
 *    and its next run; a paused job comes last, said paused;
 *  - a phone reads it with no horizontal scroll, and the screen passes axe;
 *  - no agenda published is said, never an empty list.
 */
import { test, expect, type MockRoute } from '../fixtures';
import { scanPage } from '../a11y/scan';
import { keepShot } from '../fixtures/evidence';
import { expectNoOverflow } from './overflow-report';

/** Minutes from now, as the leader would have published it a moment ago. */
function inMinutes(minutes: number): string {
  return new Date(Date.now() + minutes * 60_000).toISOString();
}

const CRON = {
  year: '*',
  month: '*',
  day: '*',
  week: '*',
  day_of_week: '*',
  hour: '3',
  minute: '0',
  second: '0',
};

function agenda(): Record<string, unknown> {
  return {
    publish_interval_seconds: 60,
    agenda: {
      published_at: new Date(Date.now() - 20_000).toISOString(),
      timezone: 'Etc/UTC',
      jobs: [
        {
          id: 'memory_cleanup',
          trigger: 'cron',
          interval_seconds: null,
          jitter_seconds: null,
          cron: CRON,
          run_at: null,
          next_run_at: inMinutes(600),
        },
        {
          id: 'psyche_dream_cycle',
          trigger: 'cron',
          interval_seconds: null,
          jitter_seconds: null,
          cron: { ...CRON, day_of_week: 'sun' },
          run_at: null,
          next_run_at: inMinutes(3000),
        },
        {
          id: 'reminder_notification',
          trigger: 'interval',
          interval_seconds: 60,
          jitter_seconds: 9,
          cron: null,
          run_at: null,
          next_run_at: inMinutes(1),
        },
        {
          id: 'user_mcp_pool_eviction',
          trigger: 'interval',
          interval_seconds: 300,
          jitter_seconds: 45,
          cron: null,
          run_at: null,
          next_run_at: null,
        },
      ],
    },
  };
}

function routes(body: () => Record<string, unknown>): MockRoute[] {
  return [
    {
      url: '**/api/v1/admin/scheduler/agenda',
      handler: async route => {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(body()),
        });
      },
    },
  ];
}

test.describe('admin jobs agenda (superuser)', () => {
  test('lists the jobs soonest first, in words, and reads on a phone', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ is_superuser: true });
    await mockApi(routes(agenda));

    await page.goto('/fr/dashboard/settings?section=admin-scheduler');

    const list = page.getByRole('list', { name: "Tâches en arrière-plan, les plus proches d'abord" });
    await expect(list).toBeVisible();
    const rows = list.getByRole('listitem');
    await expect(rows).toHaveCount(4);
    await expect(rows.nth(0)).toContainText('Envoi des rappels dus');
    await expect(rows.nth(0)).toContainText('Toutes les minutes');
    await expect(rows.nth(0)).toContainText("jusqu'à 9 s de décalage");
    await expect(rows.nth(1)).toContainText(
      "Effacement des faits ponctuels que rien n'a rappelés et des échanges arrivés à échéance"
    );
    await expect(rows.nth(1)).toContainText('Tous les jours à 03:00 (Etc/UTC)');
    await expect(rows.nth(2)).toContainText('Récit hebdomadaire de la psyché');
    await expect(rows.nth(2)).toContainText('Chaque dimanche à 03:00 (Etc/UTC)');
    await expect(rows.nth(3)).toContainText('Fermeture des connexions MCP personnelles inactives');
    await expect(rows.nth(3)).toContainText('En pause');
    await expect(page.getByText(/4 tâches, publiées par le leader du planificateur le/)).toBeVisible();
    await keepShot(page, 'admin-scheduler-agenda-1280.png');

    const scan = await scanPage(page, testInfo, 'settings (job agenda)', '#settings-section-admin-scheduler');
    expect(scan.blocking, `axe violations, the job agenda:\n${scan.summary}`).toHaveLength(0);

    await page.setViewportSize({ width: 390, height: 844 });
    await expect(rows.nth(0)).toBeVisible();
    await expectNoOverflow(page, 'job agenda @390px');
    await keepShot(page, 'admin-scheduler-agenda-390.png');
  });

  test('says when no agenda was published', async ({ page, authenticate, mockApi }) => {
    await authenticate({ is_superuser: true });
    await mockApi(routes(() => ({ agenda: null, publish_interval_seconds: 60 })));

    await page.goto('/en/dashboard/settings?section=admin-scheduler');

    await expect(page.getByText(/No agenda has been published/)).toBeVisible();
    await expect(page.getByText(/every 60 s/)).toBeVisible();
    await expect(page.getByRole('list', { name: 'Background jobs, soonest first' })).toHaveCount(0);
  });
});
