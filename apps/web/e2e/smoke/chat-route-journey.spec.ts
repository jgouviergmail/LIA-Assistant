/** Provider formatter + archived registry/card HTML, read in the Docker UI. */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import { test, expect, waitForHydration } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

interface Reference {
  id: string;
  language: string;
  html: string;
}
const references: Reference[] = JSON.parse(
  readFileSync(
    path.join(
      __dirname,
      '../../../api/tests/unit/domains/agents/display/card_reference_corpus.json'
    ),
    'utf8'
  )
);

/**
 * The label each end of the route wears over its clock, in the card's language
 * (`_DISPLAY_ORIGIN` and `_DISPLAY_DESTINATION`, `apps/api/src/core/i18n_v3.py`).
 */
const ENDS = {
  fr: { departure: 'Départ', arrival: 'Arrivée' },
  en: { departure: 'From', arrival: 'To' },
} as const;

for (const sample of [
  { width: 1280, language: 'fr', theme: 'light' },
  { width: 1280, language: 'fr', theme: 'dark' },
  { width: 390, language: 'fr', theme: 'light' },
  { width: 390, language: 'en', theme: 'dark' },
  { width: 320, language: 'fr', theme: 'oled' },
] as const) {
  test(`received journey at ${sample.width}px in ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const reference = references.find(
      item => item.id === 'route_details' && item.language === sample.language
    );
    if (!reference) throw new Error('Missing backend route reference');
    await page.setViewportSize({ width: sample.width, height: 1200 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await prepareTheme(page, sample.theme);
    await authenticate({
      language: sample.language,
      response_display_mode: 'cards',
      theme: sample.theme,
    });
    await mockApi([
      ...loadedChatRoutes(),
      {
        url: '**/api/v1/conversations/me/messages*',
        json: {
          messages: [
            {
              id: '00000000-0000-4000-8000-00000000c406',
              role: 'assistant',
              content: reference.html,
              created_at: '2026-10-03T09:30:00Z',
              metadata: null,
            },
          ],
          conversation_id: '00000000-0000-4000-8000-00000000c0h1',
          total_count: 1,
          has_more: false,
          next_cursor: null,
        },
      },
    ]);
    let mapRequests = 0;
    await page.route('**/api/v1/connectors/google-routes/static-map*', async route => {
      mapRequests += 1;
      await route.fulfill({ status: 429, json: { detail: 'quota_exceeded' } });
    });
    await page.goto(`/${sample.language}/dashboard/chat`);
    await waitForHydration(page);
    await awaitStyledPage(page, 'received route journey');
    const html = page.locator('html');
    const dark = sample.theme !== 'light';
    await expect(html).toHaveClass(dark ? /\bdark\b/ : /\blight\b/);
    await expect(html).not.toHaveClass(dark ? /\blight\b/ : /\bdark\b/);
    await expect(html).toHaveCSS('color-scheme', dark ? 'dark' : 'light');
    await expect(page.locator('html[data-oled]')).toHaveCount(sample.theme === 'oled' ? 1 : 0);
    const card = page.locator('.lia-card.lia-route');
    const fallback = card.locator('.lia-card-image-fallback');
    await expect(fallback).toBeVisible();
    // A refused static image remains a compact notice, not an empty map-sized frame.
    const fallbackBox = await fallback.boundingBox();
    const stageBox = await card.locator('.lia-route-map__stage').boundingBox();
    if (!fallbackBox || !stageBox) throw new Error('Missing failed-map geometry');
    expect(stageBox.height).toBeLessThanOrEqual(fallbackBox.height + 1);
    expect(mapRequests).toBe(1);
    await expect(card).toContainText('Place Bellecour');
    // Each end carries its own clock under its label (`render_route_ends`).
    for (const [label, clock] of [
      [ENDS[sample.language].departure, '09:30'],
      [ENDS[sample.language].arrival, '09:43'],
    ] as const) {
      const end = card.locator('.lia-route__endpoint-content').filter({
        has: page.locator('.lia-route__endpoint-label').getByText(label, { exact: true }),
      });
      await expect(end.locator('.lia-route__endpoint-clock')).toBeVisible();
      await expect(end.locator('.lia-route__endpoint-clock')).toContainText(clock);
    }
    for (const summary of await card.locator('summary').all()) {
      await summary.focus();
      await summary.press('Enter');
      await expect(summary).toBeFocused();
      expect((await summary.boundingBox())?.height).toBeGreaterThanOrEqual(44);
    }
    await expect(card.getByText('M D', { exact: true })).toBeVisible();
    await expect(card.getByText(/(?:Departure|Départ).*(?:09:34|9:34 AM)/)).toBeVisible();
    await expect(card.getByText(/(?:Arrival|Arrivée).*(?:09:41|9:41 AM)/)).toBeVisible();
    await expect(card.getByText('OTHER_RECEIVED_JOURNEY', { exact: true })).toBeVisible();
    await expect(card.getByText('350 m · 4 min', { exact: true })).toBeVisible();
    await expect(page.locator('.lia-action-btn[href*="travelmode=transit"]').first()).toBeVisible();
    // Reduced motion must remove the reveal, including its initial transparent frame.
    const readableDetails = card.locator('.lia-route-step[open] > .lia-route-step__detail');
    expect(await readableDetails.count()).toBeGreaterThan(0);
    for (const detail of await readableDetails.all()) {
      await expect(detail).toHaveCSS('animation-name', 'none');
    }
    await expectNoOverflow(page, `route ${sample.width} ${sample.theme}`);
    const accessibility = await new AxeBuilder({ page })
      .include('.lia-multi-domain')
      .withTags(['wcag2a', 'wcag2aa', 'wcag21aa'])
      .analyze();
    expect(accessibility.violations).toEqual([]);
    await page.setViewportSize({ width: sample.width, height: 4000 });
    await card.screenshot({
      path: test.info().outputPath(`route-${sample.theme}.png`),
      style: 'nextjs-portal { display: none !important; }',
    });
  });
}
