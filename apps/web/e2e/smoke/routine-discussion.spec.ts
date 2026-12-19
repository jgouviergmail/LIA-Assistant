/**
 * The routine form — where a routine runs (ADR-378 amendment 2026-12-18), hermetic.
 *
 * The routines' list and the account's discussions are mocked as the API
 * serves them; every other call dies on the catch-all. Proves in a real browser
 * with the real locales that:
 *  - every group of the form names itself on its band, and « Où elle s'exécute »
 *    is asked after the whole « when », before how it runs;
 *  - a new discussion is sent by the name typed, trimmed, and a name two
 *    discussions bear is refused before the save;
 *  - a card names the discussion its routine runs in, and the link of a
 *    routine's proposal runs it there;
 *  - the open form passes axe, and a phone reads it with no horizontal scroll.
 */
import { test, expect, type MockRoute } from '../fixtures';
import { scanPage } from '../a11y/scan';
import { appConfig } from '../fixtures/app-config';
import { ANNEX_DISCUSSION_ID, discussionFixture } from '../fixtures/discussions';
import { keepShot } from '../fixtures/evidence';
import { expectNoOverflow } from './overflow-report';

const APPEARS_COLD = 60_000;

const CONVERSATION_RULES = {
  creation_enabled: true,
  background_runs_enabled: true,
  title_max_length: 500,
  title_pattern: '^[^\\u0000]*$',
  offset_max: 10_000,
  page_default_limit: 30,
  page_max_limit: 100,
};

function discussion(id: string, title: string): Record<string, unknown> {
  return {
    id,
    user_id: '00000000-0000-4000-8000-000000000001',
    kind: 'secondary',
    revision: 0,
    title,
    message_count: 3,
    total_tokens: 120,
    created_at: '2026-12-10T08:00:00Z',
    updated_at: '2026-12-17T08:00:00Z',
  };
}

/** A routine as the list serves it, running where `target` says. */
function routine(id: string, title: string, target: Record<string, unknown>) {
  return {
    id,
    user_id: '00000000-0000-4000-8000-000000000001',
    title,
    action_prompt: 'Résume mes mails',
    recurrence: {
      freq: 'daily',
      interval: 1,
      anchor_date: '2026-12-01',
      byweekday: [],
      bymonthday: [],
      bymonth: [],
      nth_weekday: null,
      times: { mode: 'at', at: [{ hour: 8, minute: 0 }] },
      end: { kind: 'never', on_date: null, after_count: null },
    },
    user_timezone: 'Europe/Paris',
    trigger_kind: 'time',
    condition_config: null,
    requires_approval: false,
    notify_only_when_new: false,
    execution_mode: 'react',
    mcp_preapproved_servers: [],
    next_trigger_at: '2026-12-19T07:00:00Z',
    is_enabled: true,
    status: 'active',
    last_executed_at: null,
    execution_count: 0,
    consecutive_failures: 0,
    last_error: null,
    schedule_display: '08:00',
    times_of_day: ['08:00'],
    runs_per_day: 1,
    week_slots: [],
    next_occurrences: ['2026-12-19T07:00:00Z'],
    target_discussion: target,
    created_at: '2026-12-01T08:00:00Z',
    updated_at: '2026-12-01T08:00:00Z',
  };
}

const ROUTES: MockRoute[] = [
  { url: '**/api/v1/config', json: { ...appConfig, conversations: CONVERSATION_RULES } },
  { url: /\/api\/v1\/connectors(?:\?fresh=true)?$/, json: { connectors: [] } },
  {
    url: '**/api/v1/scheduled-actions/week',
    json: { week_start: '2026-12-14', days: [], actions: [] },
  },
  {
    url: '**/api/v1/scheduled-actions',
    json: {
      scheduled_actions: [],
      total: 0,
      recurrence_limits: { max_times_per_day: 12, min_step_minutes: 15, max_series_count: 500 },
    },
  },
  {
    url: /\/api\/v1\/conversations\?/,
    json: {
      items: [
        discussion('00000000-0000-4000-8000-0000000000d1', 'Veille'),
        discussion('00000000-0000-4000-8000-0000000000d2', 'Projet'),
        discussion('00000000-0000-4000-8000-0000000000d3', 'Projet'),
      ],
      total_count: 3,
      offset: 0,
      limit: 100,
    },
  },
  { url: '**/api/v1/usage/**', json: {} },
  { url: '**/api/v1/mcp/admin-servers', json: [] },
  { url: '**/api/v1/mcp/servers', json: { servers: [], total: 0 } },
];

test.describe('the routine form — where it runs', () => {
  test('asks where after the whole « when », sends a new discussion by its name', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    let created: Record<string, unknown> | null = null;
    await page.route('**/api/v1/scheduled-actions', async route => {
      if (route.request().method() !== 'POST') return route.fallback();
      created = route.request().postDataJSON();
      await route.fulfill({ status: 400, json: { detail: { code: 'stop_here' } } });
    });
    await page.goto('/fr/dashboard/settings?section=scheduled-actions');
    await page.getByRole('button', { name: 'Ajouter' }).click({ timeout: APPEARS_COLD });
    const form = page.getByRole('dialog');
    await expect(form).toBeVisible();

    // Every section title on its band — the schedule editor's own included — and
    // « where » after the whole « when », before « how ». A title carries its
    // icon (the charter); a legend without one labels a field's group of boxes.
    const titles = form.locator('fieldset > legend:has(svg)');
    const names = await titles.evaluateAll(legends =>
      legends.map(legend => (legend.textContent ?? '').trim())
    );
    expect(names).toEqual([
      "Ce qu'il faut faire",
      "Quand elle s'exécute",
      'Quand',
      "Où elle s'exécute",
      'Exécution',
    ]);
    for (const title of await titles.all()) {
      await expect(title).toHaveClass(/bg-primary\/15/);
    }

    await form.getByLabel('Titre', { exact: true }).fill('Revue');
    await form.getByLabel("Instruction pour l'assistant").fill('Résume mes mails');
    await form.getByRole('combobox', { name: 'Discussion' }).click();
    await page.getByRole('option', { name: 'Nouvelle discussion…' }).click();
    const name = form.getByLabel('Nom de la nouvelle discussion');

    // A name two discussions bear is refused before anything leaves.
    await name.fill('Projet');
    await expect(form.getByRole('alert')).toContainText('Plusieurs discussions portent ce nom');
    await expect(form.getByRole('button', { name: 'Enregistrer' })).toBeDisabled();

    await name.fill('  Lectures  ');
    await keepShot(form, 'routine-form-where-fr.png');
    const { blocking, summary } = await scanPage(page, testInfo, 'routine form', '[role=dialog]');
    expect(blocking, `axe violations on the routine form:\n${summary}`).toHaveLength(0);

    await form.getByRole('button', { name: 'Enregistrer' }).click();
    await expect.poll(() => created).not.toBeNull();
    expect(created).toMatchObject({ target_conversation_title: 'Lectures' });
    expect(created).not.toHaveProperty('target_conversation_id');
    // The whole form at once, for whoever reads the evidence: every band in place.
    await page.setViewportSize({ width: 1280, height: 2800 });
    await keepShot(form, 'routine-form-whole-fr.png');
  });

  test('a card says the side discussion it runs in, and one still to make', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await mockApi([
      {
        url: '**/api/v1/scheduled-actions',
        json: {
          scheduled_actions: [
            routine('00000000-0000-4000-8000-0000000000a1', 'Revue', {
              state: 'live',
              id: '00000000-0000-4000-8000-0000000000d1',
              title: 'Veille',
            }),
            routine('00000000-0000-4000-8000-0000000000a2', 'Lecture', {
              state: 'to_create',
              id: null,
              title: 'Lectures',
            }),
            routine('00000000-0000-4000-8000-0000000000a3', 'Point', {
              state: 'main',
              id: null,
              title: null,
            }),
          ],
          total: 3,
          recurrence_limits: { max_times_per_day: 12, min_step_minutes: 15, max_series_count: 500 },
        },
      },
    ]);
    await page.goto('/fr/dashboard/settings?section=scheduled-actions');

    const lines = page.getByText(/^Discussion /);
    await expect(lines).toHaveCount(2, { timeout: APPEARS_COLD });
    await expect(page.getByText('Lectures · créée à la première exécution')).toBeVisible();
    await expect(page.getByText('Veille', { exact: true })).toBeVisible();
    await keepShot(page, 'routine-cards-where-fr.png', { fullPage: true });
  });

  test("a proposal's link runs the routine in the routine's discussion", async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // The link the server files with the proposal of a routine that asks first
    // (`scheduled_action_notices.send_approval_notification`): its discussion,
    // then its instruction.
    const user = await authenticate({ language: 'fr' });
    const fixture = discussionFixture(user.id, { annexTitle: 'Veille' });
    await mockApi(fixture.routes);
    await page.goto(
      `/fr/dashboard/chat?conversation=${ANNEX_DISCUSSION_ID}&intent=${encodeURIComponent('Résume mes mails')}`
    );

    await expect(page.getByText('Réponse dans la bonne discussion')).toBeVisible({
      timeout: APPEARS_COLD,
    });
    expect(fixture.turns).toMatchObject([
      {
        message: 'Résume mes mails',
        conversation_id: ANNEX_DISCUSSION_ID,
        conversation_revision: 0,
      },
    ]);
  });

  test('reads on a phone with no horizontal scroll', async ({ page, authenticate, mockApi }) => {
    await page.setViewportSize({ width: 320, height: 720 });
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings?section=scheduled-actions');
    await page.getByRole('button', { name: 'Ajouter' }).click({ timeout: APPEARS_COLD });
    const form = page.getByRole('dialog');
    await form.getByRole('combobox', { name: 'Discussion' }).click();
    await page.getByRole('option', { name: 'Nouvelle discussion…' }).click();
    await form.getByLabel('Nom de la nouvelle discussion').fill('Une veille au nom bien long');

    await expectNoOverflow(page, 'routine form, a long new discussion name, 320 px');
    await keepShot(form, 'routine-form-where-fr-320.png');
    // The bands in the two depths of dark, for whoever reads the evidence.
    for (const theme of ['dark', 'oled'] as const) {
      await page.evaluate(depth => {
        document.documentElement.classList.add('dark');
        document.documentElement.toggleAttribute('data-oled', depth === 'oled');
      }, theme);
      await keepShot(form, `routine-form-where-fr-320-${theme}.png`);
    }
  });
});
