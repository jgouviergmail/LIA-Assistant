/**
 * The inbox analysis in the settings (2026-11-25) — hermetic journey.
 *
 * The section reads `GET /mail-analysis/settings` where the deployment mounts the analysis and
 * shows the person's two switches and the senders they classed: the same form as the panel's
 * dialog above the Tools' mailbox, behind a second door. Proven in a browser at a phone's width
 * and a desktop one, light and dark: nothing past the right edge (a long sender address
 * included), no blocking axe finding; each switch is changed by keyboard alone, its request
 * carrying exactly that change, the switch keeping the focus while it saves and adopting the
 * server's answer; a refused change is said and nothing moves; where the operator switched the
 * analysis off, the section says so and the person's record stays readable; the link opens the
 * Tools' mailbox.
 */
import type { Page } from '@playwright/test';

import { test, expect, type MockRoute } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { scanPage } from '../a11y/scan';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';
import type { MailAnalysisSettings } from '../../src/types/mail-analysis';

const LONG_SENDER =
  'notifications-de-facturation-et-de-renouvellement@service-clients.exemple-tres-long.example';

interface Played {
  /** Every change the section sent, in order. */
  sent: unknown[];
  /** What the person's switches say now: a change is adopted from the server's answer. */
  state: MailAnalysisSettings;
}

function routes(played: Played, { refuse = false }: { refuse?: boolean } = {}): MockRoute[] {
  return [
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, workbench_enabled: true, mail_analysis_enabled: true },
        capabilities: {
          workbench: { enabled: true, family: 'work' },
          mail_analysis: { enabled: played.state.available, family: 'work' },
        },
      },
    },
    {
      url: /\/api\/v1\/mail-analysis\/settings$/,
      method: 'GET',
      handler: async route => {
        await route.fulfill({ json: played.state });
      },
    },
    {
      url: /\/api\/v1\/mail-analysis\/settings$/,
      method: 'PATCH',
      handler: async route => {
        const change = route.request().postDataJSON() as Partial<MailAnalysisSettings>;
        played.sent.push(change);
        if (refuse) {
          await route.fulfill({
            status: 403,
            json: { detail: { error_code: 'CAPABILITY_DISABLED' } },
          });
          return;
        }
        played.state = { ...played.state, ...change };
        await route.fulfill({ status: 204, body: '' });
      },
    },
    {
      url: /\/api\/v1\/mail-analysis\/rules$/,
      method: 'GET',
      json: [
        {
          id: '00000000-0000-4000-8000-0000000000b1',
          sender_address: LONG_SENDER,
          category: 'billing',
          created_at: '2026-11-24T08:00:00Z',
        },
      ],
    },
  ];
}

function played(overrides: Partial<MailAnalysisSettings> = {}): Played {
  return {
    sent: [],
    state: { available: true, enabled: true, attachment_text_enabled: true, ...overrides },
  };
}

async function openSection(page: Page, lng: string) {
  await page.goto(`/${lng}/dashboard/settings?section=mail-analysis`);
  await awaitStyledPage(page, `inbox analysis settings (${lng})`);
  await expect(page.locator('#settings-section-mail-analysis')).toBeVisible({ timeout: 20_000 });
}

for (const sample of [
  { width: 390, theme: 'dark', lng: 'fr', enabled: 'Analyser ma boîte' },
  { width: 1280, theme: 'light', lng: 'en', enabled: 'Analyse my inbox' },
] as const) {
  test(`the inbox analysis section reads whole @ ${sample.width}px ${sample.theme} ${sample.lng}`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: sample.lng });
    await mockApi(routes(played()));
    await openSection(page, sample.lng);

    const section = page.locator('#settings-section-mail-analysis');
    await expect(section.getByRole('switch', { name: sample.enabled })).toBeChecked();
    await expect(section.getByText(LONG_SENDER)).toBeVisible();

    await expectNoOverflow(page, `inbox analysis settings @${sample.width} ${sample.theme}`);
    await page.screenshot({ path: testInfo.outputPath(`section-${sample.width}.png`) });
    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      `inbox analysis settings @${sample.width} ${sample.theme}`
    );
    expect(blocking, summary).toEqual([]);
  });
}

test('each switch is changed by keyboard alone, keeps the focus and adopts the answer', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'en' });
  const api = played();
  await mockApi(routes(api));
  await openSection(page, 'en');
  const section = page.locator('#settings-section-mail-analysis');

  const analysis = section.getByRole('switch', { name: 'Analyse my inbox' });
  await analysis.focus();
  await page.keyboard.press('Space');
  await expect(analysis).not.toBeChecked();
  await expect(analysis).toBeFocused();

  const document = section.getByRole('switch', { name: 'Read the first document' });
  await document.focus();
  await page.keyboard.press('Space');
  await expect(document).not.toBeChecked();
  await expect(document).toBeFocused();

  // One request per change, each carrying that change alone.
  expect(api.sent).toEqual([{ enabled: false }, { attachment_text_enabled: false }]);

  await analysis.focus();
  await page.keyboard.press('Space');
  await expect(analysis).toBeChecked();
  expect(api.sent.at(-1)).toEqual({ enabled: true });
});

test('a refused change is said, and the switch stays where the server left it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'en' });
  // The operator switched the analysis off; the person's record still says it was on.
  const api = played({ available: false, enabled: false });
  await mockApi(routes(api, { refuse: true }));
  await openSection(page, 'en');
  const section = page.locator('#settings-section-mail-analysis');

  await expect(
    section.getByText(
      'The analysis is switched off on this instance: what it analysed stays readable.'
    )
  ).toBeVisible();
  const analysis = section.getByRole('switch', { name: 'Analyse my inbox' });
  await expect(analysis).not.toBeChecked();

  await analysis.focus();
  await page.keyboard.press('Space');

  await expect(page.getByText('That did not work: try again.')).toBeVisible();
  await expect(analysis).not.toBeChecked();
  await expect(analysis).toBeFocused();
  expect(api.sent).toEqual([{ enabled: true }]);
});

test('the section opens the analysis where the mails are shown', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'en' });
  await mockApi(routes(played()));
  await openSection(page, 'en');

  const link = page
    .locator('#settings-section-mail-analysis')
    .getByRole('link', { name: 'Open the analysis in Tools › Mail' });
  await expect(link).toHaveAttribute('href', '/en/dashboard/tools/mail');
});
