/**
 * Accessibility journeys — axe WCAG 2.x A/AA on the high-risk authenticated
 * pages, plus reflow/zoom and keyboard reachability (audit AC-002).
 *
 * Extends the foundation smoke (axe-smoke.spec.ts) to the journeys the audit
 * called out: chat, settings, spaces and the admin screens. Every page is
 * scanned hermetically (mocked API, 501 catch-all) with `color-contrast`
 * blocking, and per-page reports are archived as attachments by `scanPage`.
 *
 * Reflow (WCAG 1.4.10): at 320 CSS px — the 400 % zoom equivalent of a
 * 1280 px layout — the page must not scroll horizontally. The 200 % zoom
 * equivalent (640 px) is scanned with axe as well: DOM-level contrast and
 * naming must survive responsive re-layout.
 *
 * Keyboard: from the page body, Tab must reach visibly-focusable controls —
 * a minimal reachability check complementing the per-component RTL tests.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';

import {
  test,
  expect,
  briefingCardsMock,
  openSettingsGroup,
  unfoldSettingsRail,
  type MockRoute,
} from '../fixtures';
import { relationsData } from '../fixtures/relations';
import { scanPage } from './scan';

// --- Hermetic payloads (mirroring the smoke specs' shapes) -------------------

const assistantMessage = {
  id: '00000000-0000-4000-8000-00000000m001',
  role: 'assistant',
  content: 'Here is your **answer** with a [link](https://example.com/doc).',
  message_metadata: null,
  created_at: '2026-07-15T10:00:00Z',
  tokens_in: null,
  tokens_out: null,
  tokens_cache: null,
  cost_eur: null,
  google_api_requests: null,
  stt_provider: null,
};

const chatData: MockRoute[] = [
  {
    url: '**/api/v1/conversations/me',
    json: {
      id: '00000000-0000-4000-8000-00000000c001',
      user_id: '00000000-0000-4000-8000-000000000001',
      title: 'E2E',
      message_count: 1,
      total_tokens: 0,
      created_at: '2026-07-15T09:00:00Z',
      updated_at: '2026-07-15T10:00:00Z',
    },
  },
  {
    url: '**/api/v1/conversations/me/messages*',
    json: {
      messages: [assistantMessage],
      conversation_id: '00000000-0000-4000-8000-00000000c001',
      total_count: 1,
      has_more: false,
      next_cursor: null,
    },
  },
  { url: '**/api/v1/conversations/me/totals', json: {} },
  { url: '**/api/v1/agents/health', json: { status: 'healthy', graph_compiled: true } },
];

const spacesData: MockRoute[] = [
  {
    url: '**/api/v1/rag-spaces*',
    json: {
      spaces: [
        {
          id: '00000000-0000-4000-8000-00000000s001',
          name: 'Project docs',
          description: 'Specs and notes',
          is_active: true,
          document_count: 3,
          ready_document_count: 3,
          total_size: 123456,
          created_at: '2026-07-01T09:00:00Z',
          updated_at: '2026-07-14T09:00:00Z',
        },
      ],
      total: 1,
    },
  },
];

const spaceDetailData: MockRoute[] = [
  ...spacesData,
  {
    url: '**/api/v1/rag-spaces/00000000-0000-4000-8000-00000000s001*',
    json: {
      id: '00000000-0000-4000-8000-00000000s001',
      name: 'Project docs',
      description: 'Specs and notes',
      is_active: true,
      document_count: 1,
      ready_document_count: 1,
      total_size: 123456,
      created_at: '2026-07-01T09:00:00Z',
      updated_at: '2026-07-14T09:00:00Z',
      documents: [
        {
          id: '00000000-0000-4000-8000-00000000d001',
          original_filename: 'spec.pdf',
          file_size: 123456,
          content_type: 'application/pdf',
          status: 'ready',
          error_message: null,
          chunk_count: 12,
          embedding_model: 'text-embedding-3-small',
          embedding_tokens: 3400,
          embedding_cost_eur: 0.0004,
          source_type: 'upload',
          drive_file_id: null,
          created_at: '2026-07-01T10:00:00Z',
        },
      ],
      drive_sources: [],
    },
  },
];

const adminData: MockRoute[] = [
  {
    url: '**/api/v1/admin/image-pricing/pricing*',
    json: {
      total: 1,
      page: 1,
      page_size: 20,
      total_pages: 1,
      entries: [
        {
          id: '9a7c2c46-0000-4000-8000-000000000042',
          provider: 'openai',
          model: 'gpt-image-1',
          quality: 'high',
          size: '1024x1024',
          cost_per_image_usd: '0.1670',
          effective_from: '2026-01-01T00:00:00Z',
          is_active: true,
        },
      ],
    },
  },
];

async function assertNoHorizontalScroll(page: import('@playwright/test').Page) {
  const overflow = await page.evaluate(() => {
    const el = document.scrollingElement ?? document.documentElement;
    return el.scrollWidth - el.clientWidth;
  });
  expect(overflow, 'page must reflow without horizontal scroll').toBeLessThanOrEqual(1);
}

test.describe('accessibility journeys (axe, hermetic)', () => {
  test('chat page scans clean and is keyboard-reachable', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate();
    await mockApi(chatData);
    await page.goto('/en/dashboard/chat');
    await expect(page.getByText('answer')).toBeVisible();

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/chat');
    expect(blocking, `axe violations on /dashboard/chat:\n${summary}`).toHaveLength(0);

    // Keyboard reachability: Tab from the body reaches focusable controls.
    await page.locator('body').press('Tab');
    const focused = page.locator(':focus');
    await expect(focused).toBeVisible();
  });

  test('settings page scans clean', async ({ page, authenticate, mockApi }, testInfo) => {
    await authenticate();
    await mockApi([]);
    await page.goto('/en/dashboard/settings');
    await expect(page.getByRole('main')).toBeVisible();

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/settings');
    expect(blocking, `axe violations on /dashboard/settings:\n${summary}`).toHaveLength(0);

    // The rail folds its groups on arrival (2026-12-23), and axe reads no folded content:
    // the scan above saw the bands alone. Unfolded, the rail shows every row — its toned
    // glyphs, its names — which is the half of this page it no longer covers.
    await unfoldSettingsRail(page.getByRole('navigation', { name: 'Settings sections' }));
    const unfolded = await scanPage(page, testInfo, '/dashboard/settings#rail-unfolded');
    expect(
      unfolded.blocking,
      `axe violations on the unfolded settings rail:\n${unfolded.summary}`
    ).toHaveLength(0);
  });

  test('the routines list and its upcoming runs scan clean', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // The scan above mocks nothing, so `/scheduled-actions` 501s and the
    // section renders empty: the routine rows — and the two coloured markers
    // the upcoming-runs preview introduced, a 70%-opacity zone name and a
    // clock-change warning — have never been contrast-checked.
    //
    // The two instants below straddle the end of summer time in Paris: same
    // wall clock, different offset, which is exactly when the warning renders.
    await authenticate();
    await mockApi([
      {
        url: '**/api/v1/scheduled-actions**',
        json: {
          // `scheduled_actions`, not `actions`: the hook reads
          // `listData?.scheduled_actions ?? []`, so a wrong key here yields an
          // empty list that looks exactly like a working mock.
          scheduled_actions: [
            {
              id: '00000000-0000-4000-8000-00000000ac01',
              user_id: '00000000-0000-4000-8000-000000000001',
              title: 'Revue du matin',
              action_prompt: 'Résume ma journée',
              recurrence: {
                freq: 'weekly',
                interval: 1,
                anchor_date: '2026-10-19',
                byweekday: [1, 2, 3, 4, 5],
                bymonthday: [],
                nth_weekday: null,
                bymonth: [],
                times: {
                  mode: 'at',
                  at: [
                    { hour: 8, minute: 0 },
                    { hour: 18, minute: 0 },
                  ],
                  step_minutes: null,
                  start: null,
                  end: null,
                },
                end: { kind: 'never', on_date: null, after_count: null },
              },
              times_of_day: ['08:00', '18:00'],
              runs_per_day: 2,
              week_slots: [
                { day: 1, date: '2026-10-19', hour: 8, minute: 0, slot_at: '2026-10-19T06:00:00Z' },
                {
                  day: 1,
                  date: '2026-10-19',
                  hour: 18,
                  minute: 0,
                  slot_at: '2026-10-19T16:00:00Z',
                },
                { day: 2, date: '2026-10-20', hour: 8, minute: 0, slot_at: '2026-10-20T06:00:00Z' },
                {
                  day: 2,
                  date: '2026-10-20',
                  hour: 18,
                  minute: 0,
                  slot_at: '2026-10-20T16:00:00Z',
                },
                { day: 3, date: '2026-10-21', hour: 8, minute: 0, slot_at: '2026-10-21T06:00:00Z' },
              ],
              user_timezone: 'Europe/Paris',
              trigger_kind: 'time',
              condition_config: null,
              requires_approval: false,
              next_trigger_at: '2026-10-24T06:00:00Z',
              is_enabled: true,
              status: 'active',
              last_executed_at: '2026-10-23T06:00:00Z',
              execution_count: 12,
              consecutive_failures: 0,
              last_error: null,
              created_at: '2026-08-01T10:00:00Z',
              updated_at: '2026-08-01T10:00:00Z',
              schedule_display: 'En semaine, à 08:00 et 18:00',
              next_occurrences: ['2026-10-24T06:00:00Z', '2026-10-26T07:00:00Z'],
            },
            // A paused routine and a condition routine, so the grey chip, the
            // ringed chip and the amber/red/green states below all reach the
            // contrast scan (ADR-265) — five colours, none of them measured
            // before this journey drew them.
            {
              id: '00000000-0000-4000-8000-00000000ac02',
              user_id: '00000000-0000-4000-8000-000000000001',
              title: 'Veille en pause',
              action_prompt: 'Cherche les actualités IA',
              recurrence: {
                freq: 'weekly',
                interval: 1,
                anchor_date: '2026-10-19',
                byweekday: [1, 3, 5],
                bymonthday: [],
                nth_weekday: null,
                bymonth: [],
                times: {
                  mode: 'at',
                  at: [{ hour: 19, minute: 30 }],
                  step_minutes: null,
                  start: null,
                  end: null,
                },
                end: { kind: 'never', on_date: null, after_count: null },
              },
              times_of_day: ['19:30'],
              runs_per_day: 1,
              week_slots: [
                {
                  day: 1,
                  date: '2026-10-19',
                  hour: 19,
                  minute: 30,
                  slot_at: '2026-10-19T17:30:00Z',
                },
                {
                  day: 3,
                  date: '2026-10-21',
                  hour: 19,
                  minute: 30,
                  slot_at: '2026-10-21T17:30:00Z',
                },
                {
                  day: 5,
                  date: '2026-10-23',
                  hour: 19,
                  minute: 30,
                  slot_at: '2026-10-23T17:30:00Z',
                },
              ],
              user_timezone: 'Europe/Paris',
              trigger_kind: 'time',
              condition_config: null,
              requires_approval: false,
              next_trigger_at: '2026-10-26T18:30:00Z',
              is_enabled: false,
              status: 'active',
              last_executed_at: null,
              execution_count: 0,
              consecutive_failures: 0,
              last_error: null,
              created_at: '2026-08-01T10:00:00Z',
              updated_at: '2026-08-01T10:00:00Z',
              schedule_display: 'Toutes les semaines, le lundi, mercredi et vendredi, à 19:30',
              next_occurrences: [],
            },
            // A condition routine as the API serves it since ADR-322: no
            // schedule, the system's cadence as its sentence, and a last check
            // that could not read its source — the warning line it draws is
            // measured here.
            {
              id: '00000000-0000-4000-8000-00000000ac03',
              user_id: '00000000-0000-4000-8000-000000000001',
              title: 'Factures en retard',
              action_prompt: 'Signale les factures en retard',
              recurrence: null,
              times_of_day: [],
              runs_per_day: 0,
              week_slots: [],
              user_timezone: 'Europe/Paris',
              trigger_kind: 'condition',
              condition_config: { type: 'task_overdue', until: '2026-12-31' },
              requires_approval: true,
              next_trigger_at: '2026-10-23T10:10:00Z',
              is_enabled: true,
              status: 'active',
              last_executed_at: null,
              execution_count: 0,
              consecutive_failures: 0,
              last_error: null,
              created_at: '2026-08-01T10:00:00Z',
              updated_at: '2026-08-01T10:00:00Z',
              schedule_display: 'Checked about every 10 min, until 12/31/2026',
              next_occurrences: [],
              check_interval_minutes: 10,
              last_checked_at: '2026-10-23T10:00:00Z',
              last_check_error: 'unavailable',
            },
          ],
          total: 3,
          // What the form reads instead of a copy of its own (ADR-268, 2026-10-30).
          recurrence_limits: { max_times_per_day: 12, min_step_minutes: 15, max_series_count: 500 },
        },
      },
      // Registered AFTER the list glob on purpose: Playwright consults routes
      // in LIFO order, and `**\/scheduled-actions**` would otherwise answer
      // `/week` with the list payload, which the hook reads as "unavailable".
      {
        url: '**/api/v1/scheduled-actions/week**',
        json: {
          actions: [
            {
              id: '00000000-0000-4000-8000-00000000ac01',
              timezone: 'Europe/Paris',
              week_start: '2026-10-19',
              today: 5,
              cells: [
                {
                  day: 1,
                  date: '2026-10-19',
                  slot_at: '2026-10-19T06:00:00Z',
                  outcome: 'success',
                  run_at: '2026-10-19T06:00:04Z',
                  error: null,
                  manual: false,
                },
                {
                  day: 2,
                  date: '2026-10-20',
                  slot_at: '2026-10-20T06:00:00Z',
                  outcome: 'failure',
                  run_at: '2026-10-20T06:00:03Z',
                  error: 'TimeoutError: Execution timed out after 300s',
                  manual: false,
                },
                {
                  day: 3,
                  date: '2026-10-21',
                  slot_at: '2026-10-21T06:00:00Z',
                  outcome: 'success',
                  run_at: '2026-10-21T06:00:05Z',
                  error: null,
                  manual: false,
                },
                {
                  day: 4,
                  date: '2026-10-22',
                  slot_at: '2026-10-22T06:00:00Z',
                  outcome: 'skipped_hitl',
                  run_at: '2026-10-22T06:00:02Z',
                  error: null,
                  manual: false,
                },
                {
                  day: 5,
                  date: '2026-10-23',
                  slot_at: '2026-10-23T06:00:00Z',
                  outcome: 'success',
                  run_at: '2026-10-23T06:00:04Z',
                  error: null,
                  manual: false,
                },
              ],
            },
            {
              id: '00000000-0000-4000-8000-00000000ac02',
              timezone: 'Europe/Paris',
              week_start: '2026-10-19',
              today: 5,
              cells: [
                {
                  day: 1,
                  date: '2026-10-19',
                  slot_at: '2026-10-19T17:30:00Z',
                  outcome: null,
                  run_at: null,
                  error: null,
                  manual: null,
                },
                {
                  day: 3,
                  date: '2026-10-21',
                  slot_at: '2026-10-21T17:30:00Z',
                  outcome: null,
                  run_at: null,
                  error: null,
                  manual: null,
                },
                {
                  day: 5,
                  date: '2026-10-23',
                  slot_at: '2026-10-23T17:30:00Z',
                  outcome: null,
                  run_at: null,
                  error: null,
                  manual: null,
                },
              ],
            },
            {
              id: '00000000-0000-4000-8000-00000000ac03',
              timezone: 'Europe/Paris',
              week_start: '2026-10-19',
              today: 5,
              cells: [
                // The checks that FIRED, each at its own instant (ADR-322).
                {
                  day: 2,
                  date: '2026-10-20',
                  hour: 8,
                  minute: 17,
                  slot_at: '2026-10-20T06:17:42Z',
                  outcome: 'proposed',
                  run_at: '2026-10-20T06:17:42Z',
                  error: null,
                  manual: false,
                },
                {
                  day: 4,
                  date: '2026-10-22',
                  hour: 14,
                  minute: 7,
                  slot_at: '2026-10-22T12:07:42Z',
                  outcome: 'success',
                  run_at: '2026-10-22T12:07:42Z',
                  error: null,
                  manual: false,
                },
              ],
            },
          ],
          generated_at: '2026-10-23T10:00:00Z',
        },
      },
    ]);
    await page.goto('/en/dashboard/settings?section=scheduled-actions');
    await expect(page.getByText('Revue du matin')).toBeVisible({ timeout: 20_000 });
    // The later occurrences — and the clock-change marker they carry — fold
    // behind the per-card "Details" disclosure since ADR-208 (the visible line
    // is the next run, zone-stamped). Open it: the scan then covers the folded
    // content too, and the marker must actually be on screen, or this scans a
    // page that happens not to contain the thing it was written for.
    // The card is addressed by its title, not by position: the list sorts by
    // trigger time (ADR-265), and a condition routine — which has none — sorts
    // after the scheduled ones.
    const morningCard = page.locator('[data-routine-card]').filter({ hasText: 'Revue du matin' });
    await morningCard.locator('summary').filter({ hasText: 'Details' }).click();
    await expect(page.getByText('(clocks change)', { exact: false }).first()).toBeVisible();

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/settings#routines');
    expect(
      blocking,
      `axe violations on the routines list:
${summary}`
    ).toHaveLength(0);
  });

  test('a routine form names the MCP servers its runs confirm for themselves', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // Spec 2026-10-29 D9: a routine runs with nobody to ask, so its form may
    // tick the MCP servers whose confirmations its runs give themselves — one
    // native checkbox per server those runs can call, the stored tick checked.
    await authenticate({ language: 'en' });
    await mockApi([
      {
        url: '**/api/v1/scheduled-actions**',
        json: {
          scheduled_actions: [
            {
              id: '00000000-0000-4000-8000-00000000ad01',
              user_id: '00000000-0000-4000-8000-000000000001',
              title: 'Tidy my notes',
              action_prompt: 'Archive the notes older than a month',
              recurrence: {
                freq: 'daily',
                interval: 1,
                anchor_date: '2026-10-19',
                byweekday: [],
                bymonthday: [],
                nth_weekday: null,
                bymonth: [],
                times: {
                  mode: 'at',
                  at: [{ hour: 8, minute: 0 }],
                  step_minutes: null,
                  start: null,
                  end: null,
                },
                end: { kind: 'never', on_date: null, after_count: null },
              },
              times_of_day: ['08:00'],
              runs_per_day: 1,
              week_slots: [],
              user_timezone: 'Europe/Paris',
              trigger_kind: 'time',
              condition_config: null,
              requires_approval: false,
              execution_mode: 'react',
              mcp_preapproved_servers: ['00000000-0000-4000-8000-00000000bb01'],
              next_trigger_at: '2026-10-24T06:00:00Z',
              is_enabled: true,
              status: 'active',
              last_executed_at: null,
              execution_count: 0,
              consecutive_failures: 0,
              last_error: null,
              created_at: '2026-10-01T10:00:00Z',
              updated_at: '2026-10-01T10:00:00Z',
              schedule_display: 'Every day at 08:00',
              next_occurrences: ['2026-10-24T06:00:00Z'],
            },
          ],
          total: 1,
          recurrence_limits: { max_times_per_day: 12, min_step_minutes: 15, max_series_count: 500 },
        },
      },
      {
        url: '**/api/v1/scheduled-actions/week**',
        json: { actions: [], generated_at: '2026-10-23T10:00:00Z' },
      },
      {
        url: '**/api/v1/mcp/servers**',
        json: {
          servers: [
            {
              id: '00000000-0000-4000-8000-00000000bb01',
              name: 'Notes',
              url: 'https://notes.example.com/mcp',
              plugin_id: null,
              auth_type: 'none',
              status: 'active',
              is_enabled: true,
              domain_description: null,
              timeout_seconds: 30,
              hitl_required: null,
              iterative_mode: false,
            },
          ],
          total: 1,
        },
      },
      {
        url: '**/api/v1/mcp/admin-servers**',
        json: [
          {
            server_key: 'excalidraw',
            name: 'Excalidraw',
            description: null,
            tools_count: 1,
            tools: [],
            enabled_for_user: true,
          },
        ],
      },
    ]);
    await page.goto('/en/dashboard/settings?section=scheduled-actions');
    const card = page.locator('[data-routine-card]').filter({ hasText: 'Tidy my notes' });
    await expect(card).toBeVisible({ timeout: 20_000 });
    await card.getByRole('button', { name: 'Edit', exact: true }).click();

    const group = page.getByRole('group', { name: 'MCP servers confirmed in advance' });
    await expect(group).toBeVisible();
    await expect(group.getByRole('checkbox', { name: /Notes/ })).toBeChecked();
    await expect(group.getByRole('checkbox', { name: /Excalidraw/ })).not.toBeChecked();

    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      '/dashboard/settings#routine-form'
    );
    expect(
      blocking,
      `axe violations on the routine form:
${summary}`
    ).toHaveLength(0);
  });

  test('the generated files gallery scans clean, folded and open', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // The section is a grid of cards, each carrying a checkbox, a thumbnail
    // that is also a link, and three controls — the shape where an accessible
    // name is easiest to lose. It is scanned OPEN, filters unfolded, so the
    // scan covers the controls too rather than a page that happens to hide
    // them.
    await authenticate({ language: 'en' });
    await mockApi([
      {
        url: /\/api\/v1\/generated-assets\?/,
        json: {
          items: [
            {
              id: 'a1b2c3d4-0000-4000-8000-0000000000a1',
              title: 'Quarterly review',
              original_filename: 'generated_review.png',
              mime_type: 'image/png',
              file_size: 2048,
              origin: 'generated_image',
              conversation_id: null,
              created_at: '2026-09-10T08:00:00Z',
              expires_at: '2026-09-11T08:00:00Z',
            },
          ],
          total: 1,
          total_bytes: 2048,
          limit: 24,
          offset: 0,
          max_limit: 100,
        },
      },
      {
        url: '**/api/v1/attachments/**',
        handler: async route => {
          await route.fulfill({
            status: 200,
            contentType: 'image/png',
            body: Buffer.from(
              'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
              'base64'
            ),
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/settings?section=generated-assets');
    await expect(page.getByText('Quarterly review')).toBeVisible({ timeout: 20_000 });

    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      '/dashboard/settings#generated-assets'
    );
    expect(
      blocking,
      `axe violations on the generated files gallery:
${summary}`
    ).toHaveLength(0);
  });

  test('settings search results scan clean', async ({ page, authenticate, mockApi }, testInfo) => {
    // The listbox exists only while a query is typed, so the scan above never
    // sees it: an unlabelled listbox, an option without a name or a `mark` with
    // insufficient contrast would all pass unnoticed.
    await authenticate();
    await mockApi([]);
    await page.goto('/en/dashboard/settings');
    await expect(page.getByRole('main')).toBeVisible();

    const search = page.getByRole('combobox', { name: 'Search a setting' });
    await expect(search).toBeVisible({ timeout: 20_000 });
    await search.fill('memory');
    await expect(page.getByRole('listbox')).toBeVisible({ timeout: 10_000 });

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/settings#search');
    expect(blocking, `axe violations on the settings search popup:\n${summary}`).toHaveLength(0);
  });

  test('settings drill-down (phone) scans clean, rail and pane', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // Below `lg` the master-detail shell becomes a drill-down: the rail is the
    // landing screen, a pick replaces it with the pane and its back control.
    // Both states are phone-only DOM the desktop scans never see.
    await authenticate();
    await mockApi([]);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/en/dashboard/settings');
    const nav = page.getByRole('navigation', { name: 'Settings sections' });
    await expect(nav).toBeVisible({ timeout: 20_000 });

    // The landing as a reader meets it: every group folded, the bands alone.
    const rail = await scanPage(page, testInfo, '/dashboard/settings#rail-phone');
    expect(rail.blocking, `axe violations on the phone rail:\n${rail.summary}`).toHaveLength(0);

    // …and unfolded, with every row the folds held back from the scan above.
    await unfoldSettingsRail(nav);
    const rows = await scanPage(page, testInfo, '/dashboard/settings#rail-phone-unfolded');
    expect(
      rows.blocking,
      `axe violations on the unfolded phone rail:\n${rows.summary}`
    ).toHaveLength(0);

    await page.getByRole('button', { name: 'Appearance' }).click();
    await expect(page.locator('#settings-section-theme')).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole('button', { name: 'Back to settings' })).toBeVisible();

    const pane = await scanPage(page, testInfo, '/dashboard/settings#pane-phone');
    expect(pane.blocking, `axe violations on the phone pane:\n${pane.summary}`).toHaveLength(0);
  });

  test('the two recurrence sections scan clean on a phone', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // Test 25 of the recurrence design: both sections mount the SAME editor,
    // and it is the densest control the settings pane carries — a frequency
    // select, an interval, a day picker, a list of times and an end rule, all
    // inside a drill-down pane 390 px wide. The desktop scans never see this
    // DOM, and the editor is shared, so a violation here would land on both
    // features at once.
    await authenticate();
    await mockApi([]);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/en/dashboard/settings');
    const nav = page.getByRole('navigation', { name: 'Settings sections' });
    await expect(nav).toBeVisible({ timeout: 20_000 });
    // Both sections sit under one band, folded on arrival; it stays open across the way back.
    await openSettingsGroup(nav, 'Automation & Tracking');

    for (const section of ['Scheduled Actions', 'Reminders']) {
      await page.getByRole('button', { name: section }).click();
      await expect(page.getByRole('button', { name: 'Back to settings' })).toBeVisible({
        timeout: 20_000,
      });
      const scan = await scanPage(page, testInfo, `/dashboard/settings#${section}-phone`);
      expect(
        scan.blocking,
        `axe violations on ${section}:
${scan.summary}`
      ).toHaveLength(0);
      await page.getByRole('button', { name: 'Back to settings' }).click();
      await expect(page.getByRole('navigation', { name: 'Settings sections' })).toBeVisible();
    }
  });

  test('spaces page scans clean', async ({ page, authenticate, mockApi }, testInfo) => {
    await authenticate();
    await mockApi(spacesData);
    await page.goto('/en/dashboard/spaces');
    await expect(page.getByText('Project docs')).toBeVisible();

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/spaces');
    expect(blocking, `axe violations on /dashboard/spaces:\n${summary}`).toHaveLength(0);
  });

  test('relations overview and 360° detail scan clean', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate();
    await mockApi(relationsData);
    await page.goto('/en/dashboard/relations');
    await expect(page.getByText('Gérard Dupont')).toBeVisible();

    // The toolbar only exists past the threshold — assert it is really on
    // screen, or the scan would quietly cover a page without its controls.
    await expect(page.getByRole('combobox')).toBeVisible();

    const overview = await scanPage(page, testInfo, '/dashboard/relations');
    expect(
      overview.blocking,
      `axe violations on /dashboard/relations:\n${overview.summary}`
    ).toHaveLength(0);

    // The 360° detail is client state, not a route — scan it as its own page.
    await page.getByRole('button', { name: /^Gérard Dupont/ }).click();
    // Sections start FOLDED (a compact index): open every one, so the scan
    // covers the rows and pills inside, not just the eight headings. The
    // provider sections are a second, slower query — waiting for their
    // heading is what proves they landed before the scan.
    await expect(page.getByRole('heading', { name: 'Contact card' })).toBeVisible();
    // Clicking a collapsed toggle removes it from this set, so the first one
    // is always the next to open. Bounded: a runaway loop must fail the test,
    // not hang it.
    //
    // Scoped to `main`: the HEADER carries its own `aria-expanded` menus
    // (personality, language), and an unscoped set made the loop open a menu,
    // close it on the next click, and never converge.
    const collapsed = page.getByRole('main').getByRole('button', { expanded: false });
    for (let guard = 0; guard < 20 && (await collapsed.count()) > 0; guard += 1) {
      await collapsed.first().click();
    }
    expect(await collapsed.count()).toBe(0);
    // Twice once everything is open: in its own section and on the timeline,
    // which reads it on opening — so the count proves the timeline LANDED
    // before the scan rather than its loading placeholder.
    await expect(page.getByText(/sera en retard/)).toHaveCount(2);
    // Scoped to the CONTACT CARD, the job line in the CRM's one spelling: the
    // header states the same line under the name (owner request 2026-12-11)
    // and the debrief names the same employer in its « good to know » list,
    // so an unscoped string would not say which section it was waiting for.
    await expect(
      page
        .getByRole('button', { name: /Contact card/ })
        .locator('xpath=ancestor::section[1]')
        .getByText('Menuiserie Dupont – Menuisier')
    ).toBeVisible();

    const detail = await scanPage(page, testInfo, '/dashboard/relations#detail');
    expect(
      detail.blocking,
      `axe violations on the relations 360° detail:\n${detail.summary}`
    ).toHaveLength(0);
  });

  test('relations detail reflows at 320 CSS px without horizontal scroll', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    await mockApi(relationsData);
    await page.setViewportSize({ width: 320, height: 900 });
    await page.goto('/en/dashboard/relations');
    await expect(page.getByText('Gérard Dupont')).toBeVisible();
    await assertNoHorizontalScroll(page);

    // The section heading carries a title, a count pill AND the reply button:
    // the row that is most likely to overflow on the narrowest supported width.
    await page.getByRole('button', { name: /^Gérard Dupont/ }).click();
    // The FOLDED panel first: every section is a heading row here, and a
    // heading row is what overflows. Its content is asserted below, once
    // opened — asserting it now would be asserting a folded section is visible.
    await expect(page.getByRole('heading', { level: 2, name: 'Gérard Dupont' })).toBeVisible();
    await assertNoHorizontalScroll(page);

    // Then OPEN everything. The contact card is the widest content on the
    // page — a postal address that must wrap on its spaces and a URL that
    // cannot wrap at all — and it is folded by default, so a check that
    // stopped here would never have looked at it.
    //
    // Scoped to `main`: the header's own `aria-expanded` menus (personality,
    // language) would otherwise make this loop open and close a menu forever.
    const collapsed = page.getByRole('main').getByRole('button', { expanded: false });
    for (let guard = 0; guard < 20 && (await collapsed.count()) > 0; guard += 1) {
      await collapsed.first().click();
    }
    expect(await collapsed.count()).toBe(0);
    // Twice once everything is open: in its own section and on the timeline,
    // which reads it on opening — so the count proves the timeline LANDED
    // before the scan rather than its loading placeholder.
    await expect(page.getByText(/sera en retard/)).toHaveCount(2);
    // The contact card's address is a map link, and the address-book action
    // above it (« Directions to … ») repeats the same words: name the link.
    await expect(page.getByRole('link', { name: /Lilas Blancs/ })).toBeVisible();
    await assertNoHorizontalScroll(page);
  });

  test('the dashboard home scans clean and reflows at 320 CSS px', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // The dashboard grew a results block (four tiles), a Consumption
    // rubrique and a visible avatar picker. The four-up tile row is exactly
    // the kind of grid that reflows badly: at 320 px it must be one column,
    // not four 70 px columns pushed off the side.
    await authenticate();
    await mockApi([
      briefingCardsMock,
      {
        url: '**/api/v1/briefing/text',
        method: 'POST',
        json: {
          greeting: { text: 'Welcome back', generated_at: null, usage: null },
          synthesis: null,
          reused: false,
          state: 'ready',
        },
      },
      {
        url: '**/api/v1/product/me/results',
        json: {
          useful_results: 12,
          actions: 5,
          automations: 3,
          commitments_closed: 2,
          cycle_start: '2026-07-15T00:00:00Z',
          measured: true,
        },
      },
      { url: '**/api/v1/usage/**', json: {} },
    ]);

    await page.setViewportSize({ width: 320, height: 900 });
    await page.goto('/en/dashboard');
    // Something only the real page has: the error boundary keeps <main>.
    const avatarPicker = page.getByRole('group', { name: "Choose LIA's avatar", exact: true });
    await expect(avatarPicker).toBeVisible();
    await expect(
      avatarPicker.getByRole('img', { name: /^(Feminine|Masculine) portrait$/ })
    ).toBeVisible();
    await expect(
      avatarPicker.getByRole('button', { name: /^(Feminine|Masculine) portrait$/ })
    ).toBeVisible();
    await assertNoHorizontalScroll(page);

    // Consumption is a rubrique of the home page, never folded (owner request
    // 2026-10-21): its widest figures are always laid out, so one measure
    // taken once the section is drawn covers them.
    await expect(page.getByRole('region', { name: 'Consumption', exact: true })).toBeVisible();
    await assertNoHorizontalScroll(page);

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard@320');
    expect(
      blocking,
      `axe violations on /dashboard at 320 px:
${summary}`
    ).toHaveLength(0);
  });

  test('space detail page (upload zone) scans clean', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate();
    await mockApi(spaceDetailData);
    await page.goto('/en/dashboard/spaces/00000000-0000-4000-8000-00000000s001');
    // The row is named after its document, and so is the checkbox that selects
    // it (ADR-259) — a bare text match would find both, so wait on the row.
    await expect(page.getByRole('listitem', { name: 'spec.pdf' })).toBeVisible();

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/spaces/detail');
    expect(blocking, `axe violations on space detail:\n${summary}`).toHaveLength(0);
  });

  test('an admin settings pane scans clean (superuser)', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // Master-detail shell: the admin sections live in the rail's
    // administration block and open as a pane — no tabs any more.
    await authenticate({ is_superuser: true });
    await mockApi(adminData);
    await page.goto('/en/dashboard/settings');
    const nav = page.getByRole('navigation', { name: 'Settings sections' });
    await openSettingsGroup(nav, 'AI & Connectors');
    await nav.getByRole('button', { name: /LLM Image Pricing/ }).click();
    await expect(page.getByRole('cell', { name: 'gpt-image-1' })).toBeVisible();

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/settings#admin');
    expect(blocking, `axe violations on admin settings:\n${summary}`).toHaveLength(0);
  });

  test('dashboard scans clean in dark mode', async ({ page, authenticate, mockApi }, testInfo) => {
    // next-themes defaults to light; the user choice is persisted in
    // localStorage — seed it before any script runs so the whole page
    // renders with the dark palette (guard-proven, browser-verified here).
    await page.addInitScript(() => window.localStorage.setItem('theme', 'dark'));
    await authenticate();
    await mockApi(chatData);
    await page.goto('/en/dashboard/chat');
    await expect(page.getByText('answer')).toBeVisible();
    await expect(page.locator('html.dark')).toHaveCount(1);

    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/chat@dark');
    expect(blocking, `axe violations on /dashboard/chat (dark):\n${summary}`).toHaveLength(0);
  });

  test('login reflows at 320 CSS px (400 % zoom) without horizontal scroll', async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width: 320, height: 720 });
    await page.goto('/en/login');
    await expect(page.locator('button[type="submit"]')).toBeVisible();

    await assertNoHorizontalScroll(page);
    const { blocking, summary } = await scanPage(page, testInfo, '/login@320px');
    expect(blocking, `axe violations on /login @320px:\n${summary}`).toHaveLength(0);
  });

  test('chat reflows at 320 CSS px and scans clean at 640 px (200 % zoom)', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate();
    await mockApi(chatData);

    await page.setViewportSize({ width: 320, height: 720 });
    await page.goto('/en/dashboard/chat');
    await expect(page.getByText('answer')).toBeVisible();
    await assertNoHorizontalScroll(page);

    await page.setViewportSize({ width: 640, height: 720 });
    const { blocking, summary } = await scanPage(page, testInfo, '/dashboard/chat@640px');
    expect(blocking, `axe violations on /dashboard/chat @640px:\n${summary}`).toHaveLength(0);
  });

  test('the radio page scans clean before and on air, its bar included, and reflows', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // ADR-324: the start card (a select, a switch, a button), then the bar
    // under the header and the programme on air with its transcript and its
    // sources, then the article the programme cited, opened and translated —
    // the shapes where a name or a contrast is easiest to lose. The segment's
    // audio is the repository's own MP3, so the player really plays it and the
    // page really shows what is on air.
    const sessionId = 'a1b2c3d4-0000-4000-8000-00000000ra02';
    const articleId = 'a1b2c3d4-0000-4000-8000-00000000ra03';
    const segment = {
      seq: 1,
      format: 'opening',
      mood: 'calm',
      title: 'Good morning',
      duration_s: 20,
      transcript: [
        {
          role: 'host',
          text: 'Good morning, this is your radio.',
          offset_s: 0,
          sources: [
            {
              label: 'Example News',
              url: 'https://news.example/a',
              published_at: null,
              article_id: articleId,
            },
          ],
        },
      ],
    };
    const session = {
      session_id: sessionId,
      status: 'on_air',
      segments: [segment],
      cost_eur: 0.01,
      stop_at: null,
      startup_estimate_s: 12,
      end_reason: null,
      mood: 'calm',
      station_name: 'Morning Radio',
      cost_estimate_eur: 0.04,
      cost_estimate_s: 3600,
    };
    // Any real MP3 plays as the segment's voice: the station's own music will do.
    const audio = readFileSync(
      path.join(__dirname, '..', '..', 'public', 'radio', 'music', 'calm', 'calm-01.mp3')
    );
    await authenticate({ language: 'en' });
    await mockApi([
      {
        url: '**/api/v1/config',
        json: {
          sse: { heartbeat_interval_seconds: 30 },
          rate_limits: { enabled: false, per_minute: 60, burst: 10 },
          i18n: { supported_languages: ['en'], default_language: 'en' },
          features: { radio_enabled: true },
          capabilities: { radio: { enabled: true, family: 'media' } },
          api_version: 'v1',
        },
      },
      { url: '**/api/v1/radio/sessions', method: 'POST', status: 201, json: session },
      { url: `**/api/v1/radio/sessions/${sessionId}/playhead`, method: 'POST', json: session },
      {
        url: `**/api/v1/radio/sessions/${sessionId}/segments/1/audio`,
        handler: async route => {
          await route.fulfill({ status: 200, contentType: 'audio/mpeg', body: audio });
        },
      },
      {
        url: `**/api/v1/radio/articles/${articleId}`,
        json: {
          id: articleId,
          outlet: 'Example News',
          url: 'https://news.example/a',
          published_at: '2026-09-26T08:00:00Z',
          title: 'Rain over the capital',
          text: 'Rain is expected over the capital tonight.\n\nThe river may rise by morning.',
          complete: true,
          cut: false,
          translated: true,
          source_language: 'fr',
          translation_failed: false,
          cost_eur: 0.0021,
        },
      },
    ]);
    await page.goto('/en/dashboard/radio');

    const start = page.getByRole('main').getByRole('button', { name: 'Start the radio' });
    await expect(start).toBeVisible();
    const before = await scanPage(page, testInfo, '/dashboard/radio (start)');
    expect(before.blocking, `axe violations before the start:\n${before.summary}`).toHaveLength(0);

    await start.click();
    await expect(page.getByRole('heading', { name: 'Good morning' })).toBeVisible({
      timeout: 20_000,
    });
    // The bar carries the listener's name for the station and, beside what the
    // session has cost, what an hour of it costs (no timer stops it).
    await expect(page.getByRole('region', { name: 'Morning Radio' })).toContainText(
      '≈ €0.040 per hour'
    );
    const onAir = await scanPage(page, testInfo, '/dashboard/radio (on air)');
    expect(onAir.blocking, `axe violations on air:\n${onAir.summary}`).toHaveLength(0);

    // The original is one click away while folded: reaching it asks for no translation.
    await expect(
      page.getByRole('link', { name: 'Original — Example News, in a new tab' })
    ).toHaveAttribute('href', 'https://news.example/a');

    // The article the programme cited, folded under it: opened, it is read.
    await page
      .getByRole('region', { name: 'Articles of this session' })
      .getByText('Example News')
      .click();
    await expect(page.getByRole('article', { name: 'Rain over the capital' })).toBeVisible();
    const article = await scanPage(page, testInfo, '/dashboard/radio (article)');
    expect(article.blocking, `axe violations on the article:\n${article.summary}`).toHaveLength(0);

    await page.setViewportSize({ width: 320, height: 900 });
    await assertNoHorizontalScroll(page);
  });

  test('the radio settings scan clean, the station’s own name included', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // ADR-324: the radio's densest form — programmes and their frequencies,
    // personal sources, kinds of news, languages, the station's name, the
    // personality and the voices, the timer, the sites a listener adds — and
    // the one surface no other journey opens.
    await authenticate({ language: 'en' });
    await mockApi([
      {
        url: '**/api/v1/config',
        json: {
          sse: { heartbeat_interval_seconds: 30 },
          rate_limits: { enabled: false, per_minute: 60, burst: 10 },
          i18n: { supported_languages: ['en'], default_language: 'en' },
          features: { radio_enabled: true },
          capabilities: { radio: { enabled: true, family: 'media' } },
          api_version: 'v1',
        },
      },
      {
        url: '**/api/v1/radio/options',
        json: {
          formats: [
            {
              format: 'headlines',
              default_frequency: 'normal',
              label_key: 'radio.formats.headlines',
              stories_max: 5,
            },
            {
              format: 'column',
              default_frequency: 'rare',
              label_key: 'radio.formats.column',
              stories_max: 1,
            },
          ],
          frequencies: ['off', 'rare', 'normal', 'often'],
          sources: ['agenda', 'mails', 'health'],
          categories: ['world', 'investigation', 'voices'],
          news_languages: ['de', 'en', 'fr'],
          default_news_languages: ['en'],
          news_languages_max: 3,
          verification_modes: ['off', 'news', 'all'],
          verification_default: 'news',
          verification_checked: {
            off: [],
            news: ['headlines', 'column'],
            all: ['headlines', 'column', 'journal'],
          },
          roles: ['host', 'anchor', 'expert', 'columnist'],
          commentator_roles: ['speaker_a', 'speaker_b', 'speaker_c'],
          voices_apart: {
            host: ['speaker_a', 'speaker_b', 'speaker_c'],
            anchor: ['speaker_a', 'speaker_b', 'speaker_c'],
            expert: [],
            columnist: [],
            speaker_a: ['host', 'anchor', 'speaker_b', 'speaker_c'],
            speaker_b: ['host', 'anchor', 'speaker_a', 'speaker_c'],
            speaker_c: ['host', 'anchor', 'speaker_a', 'speaker_b'],
          },
          voices: [
            { voice_id: 'en-A', label: 'Aria', gender: 'female', language: 'en' },
            { voice_id: 'en-B', label: 'Bruno', gender: 'male', language: 'en' },
          ],
          voice_id_max_chars: 100,
          station_name_max_chars: 40,
          timer_default_minutes: 30,
          timer_max_minutes: 120,
          custom_sources_max: 10,
          source_address_max_chars: 2048,
          source_title_max_chars: 120,
          category_outlets: {
            world: [{ name: 'BBC News', language: 'en' }],
            investigation: [{ name: 'OCCRP', language: 'en' }],
            voices: [{ name: 'Global Voices', language: 'en' }],
          },
          recent_stories: { world: { en: 40 }, investigation: { en: 2 }, voices: { en: 5 } },
          recent_window_hours: 48,
          noon_from_hour: 12,
          evening_from_hour: 18,
        },
      },
      {
        url: '**/api/v1/radio/preferences',
        json: {
          frequencies: {},
          disabled_sources: [],
          disabled_feeds: [],
          news_categories: null,
          news_languages: null,
          voices: {},
          verification: null,
          timer_minutes: null,
          public_mode: false,
          personality_id: null,
          station_name: 'Morning Radio',
        },
      },
      { url: '**/api/v1/radio/sources', json: [] },
    ]);
    await page.goto('/en/dashboard/settings?section=radio');
    await page.getByText('Voices', { exact: true }).click();
    const name = page.getByRole('textbox', { name: 'Station name' });
    await expect(name).toBeVisible({ timeout: 20_000 });
    await expect(name).toHaveValue('Morning Radio');
    await expect(name).toHaveAccessibleDescription(/Leave it empty for “LIA Radio”/);

    const scan = await scanPage(page, testInfo, '/dashboard/settings#radio');
    expect(scan.blocking, `axe violations on the radio settings:\n${scan.summary}`).toHaveLength(0);
  });
});
