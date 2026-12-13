/**
 * The notice banner (ADR-406), in a browser: where it stands, how it reads, what a press
 * does, and that it never costs the chat composer its place.
 *
 * jsdom has no layout. Four facts only a browser can prove: the banner stands under the
 * header; its words take ONE line on a phone and TWO on a computer (owner decision Q4);
 * its mustard is the same in light, dark and OLED; and the chat shell subtracts its
 * MEASURED height (`--notice-banner-h`, summed in `--dashboard-bars-h`), so the composer
 * stays in the viewport (the plan's Review Focus 4).
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';

import { test, expect, loadedChatRoutes, type MockRoute } from '../fixtures';
import { appConfig, dashboardShellMocks } from '../fixtures/dashboard-shell';
import { expectNoOverflow } from './overflow-report';

const MAIN = '00000000-0000-4000-8000-0000000000c1';
// Long enough to fill more than two lines of the widest banner: the clamp, not the text,
// decides how many lines show.
const LONG =
  'Pense à rappeler le plombier avant 18 h pour la fuite sous l’évier de la cuisine, ' +
  'puis demande-lui le devis du chauffe-eau et confirme le rendez-vous de jeudi matin. ' +
  'Si jeudi ne lui convient pas, propose vendredi après 14 h ou lundi en fin de journée, ' +
  'et note sur la liste des courses le joint et le flexible qu’il faudra peut-être changer. ' +
  'Préviens aussi le syndic que l’eau sera coupée une heure pendant l’intervention.';

function notice(id: string, event: string, preview: string) {
  return {
    id,
    event,
    created_at: '2026-12-07T09:00:00Z',
    preview,
    preview_truncated: false,
    sensitive: false,
    target: {
      kind: 'chat',
      conversation_id: MAIN,
      main: true,
      message_id: `00000000-0000-4000-8000-0000000001${id.slice(1).padStart(2, '0')}`,
      message_created_at: '2026-12-07T09:00:00Z',
    },
    snooze: null,
  };
}

const NOTICES = {
  items: [
    notice('n1', 'reminder', LONG),
    notice('n2', 'routine', 'La météo du jour : 12 °C, averses l’après-midi.'),
    notice('n3', 'heartbeat', 'Ton prochain rendez-vous est dans une heure.'),
  ],
  total: 3,
  as_of: '2026-12-07T09:05:00Z',
};

/** The shell, the banner offered by the instance, and three unread notices. */
function bannerRoutes(extra: MockRoute[] = []): MockRoute[] {
  return [
    ...dashboardShellMocks,
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, notification_banner_enabled: true },
      },
    },
    { url: '**/api/v1/notifications/notices?*', json: NOTICES },
    ...extra,
  ];
}

async function applyTheme(page: Page, theme: 'light' | 'dark' | 'oled') {
  await page.evaluate(value => {
    document.documentElement.classList.toggle('dark', value !== 'light');
    document.documentElement.toggleAttribute('data-oled', value === 'oled');
  }, theme);
}

const banner = (page: Page) => page.getByRole('region', { name: /notifications non lues/i });

for (const { width, lines } of [
  { width: 1280, lines: 2 },
  { width: 390, lines: 1 },
  { width: 320, lines: 1 },
]) {
  test(`stands under the header and reads ${lines} line(s) at ${width} px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 800 });
    await authenticate({ language: 'fr' });
    await mockApi(bannerRoutes());
    await page.goto('/fr/dashboard');

    const region = banner(page);
    await expect(region).toBeVisible();
    await expect(region).toContainText('3');

    const header = await page.locator('header.lia-dashboard-header').boundingBox();
    const box = await region.boundingBox();
    expect(box && header && box.y >= header.y + header.height).toBe(true);

    // The folded words fill their clamp: their box holds exactly that many lines.
    const shown = await region
      .getByRole('button', { expanded: false })
      .first()
      .evaluate(button => {
        const words = button.querySelector('span.line-clamp-1');
        if (!words) return Number.NaN;
        return Math.round(
          words.getBoundingClientRect().height / parseFloat(getComputedStyle(words).lineHeight)
        );
      });
    expect(shown).toBe(lines);
    await expectNoOverflow(page, `notice banner at ${width}px`);

    // The same mustard in every mode (owner decision Q4), photographed for the review.
    const grounds: string[] = [];
    for (const theme of ['light', 'dark', 'oled'] as const) {
      await applyTheme(page, theme);
      grounds.push(await region.evaluate(node => getComputedStyle(node).backgroundColor));
      await page.screenshot({ path: testInfo.outputPath(`notice-banner-${width}-${theme}.png`) });
    }
    expect(new Set(grounds).size).toBe(1);
  });
}

test('marks one as read and shows the next', async ({ page, authenticate, mockApi }) => {
  const dismissed: string[] = [];
  await authenticate({ language: 'fr' });
  await mockApi(
    bannerRoutes([
      {
        url: '**/api/v1/notifications/notices/*',
        method: 'DELETE',
        handler: async route => {
          dismissed.push(new URL(route.request().url()).pathname.split('/').pop() ?? '');
          await route.fulfill({ status: 204, body: '' });
        },
      },
    ])
  );
  await page.goto('/fr/dashboard');
  const region = banner(page);
  await expect(region).toContainText('plombier');

  await region.getByRole('button', { name: 'Marquer comme lue' }).click();

  await expect(region).toContainText('La météo du jour');
  expect(dismissed).toEqual(['n1']);
});

test('unfolds, browses, and opens a message where it was written', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await authenticate({ language: 'fr' });
  await mockApi([
    ...loadedChatRoutes(),
    ...bannerRoutes([
      {
        url: '**/api/v1/notifications/notices/*',
        method: 'DELETE',
        handler: route => route.fulfill({ status: 204, body: '' }),
      },
    ]),
  ]);
  await page.goto('/fr/dashboard');
  const region = banner(page);

  await region.getByRole('button', { expanded: false }).first().click();
  await expect(region.getByText(LONG)).toBeVisible();
  for (const theme of ['light', 'dark'] as const) {
    await applyTheme(page, theme);
    await page.screenshot({ path: testInfo.outputPath(`notice-banner-unfolded-${theme}.png`) });
  }
  expect(
    (await new AxeBuilder({ page }).include('[data-eyes-target="notification"]').analyze())
      .violations
  ).toEqual([]);

  await region.getByRole('button', { name: 'Notification suivante' }).click();
  await expect(region).toContainText('La météo du jour');

  await region.getByRole('button', { name: 'Ouvrir' }).click();
  // French is the default language: the localized router opens it without a prefix.
  await expect(page).toHaveURL(/\/dashboard\/chat$/);
});

for (const viewport of [
  { width: 390, height: 800 },
  { width: 320, height: 640 },
]) {
  test(`the composer stays in the viewport with the banner shown (${viewport.width}x${viewport.height})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize(viewport);
    await authenticate({ language: 'fr' });
    await mockApi([...loadedChatRoutes(), ...bannerRoutes()]);
    await page.goto('/fr/dashboard/chat');
    const composer = page.locator('textarea').first();
    await composer.waitFor({ state: 'visible' });
    await expect(banner(page)).toBeVisible();

    // Polled: the banner mounts after its read, and the shell re-computes once the height
    // it publishes lands.
    await expect
      .poll(
        async () => {
          const box = await composer.boundingBox();
          return box ? Math.round(box.y + box.height) : Number.NaN;
        },
        { message: 'the notice banner pushed the composer below the fold' }
      )
      .toBeLessThanOrEqual(viewport.height);
    const pageOverflow = await page.evaluate(() => {
      const element = document.scrollingElement ?? document.documentElement;
      return element.scrollHeight - element.clientHeight;
    });
    expect(pageOverflow, 'the page scrolls, so the shell exceeds the viewport').toBeLessThanOrEqual(
      1
    );
  });
}
