/** Detail returns retain the list's query and origin; the list itself has no previous-page link. */
import type { Page } from '@playwright/test';

import { test, expect, waitForHydration, type MockRoute } from '../fixtures';
import { pagedMeetingTimeline, meetingTimelineRoutes } from '../fixtures/meeting-timeline';
import { meetingDetail } from '../../src/__tests__/fixtures/meeting-detail';

/** A node the meetings list really renders once hydrated. */
const TITLE = 'h1';

function meetingRoutes(): MockRoute[] {
  return [
    {
      url: '**/api/v1/config',
      json: {
        sse: { heartbeat_interval_seconds: 30 },
        rate_limits: { enabled: false, per_minute: 60, burst: 10 },
        i18n: {
          supported_languages: ['en', 'fr', 'de', 'es', 'it', 'zh'],
          default_language: 'fr',
        },
        // The destination exists only where the instance offers the feature.
        features: { meetings_enabled: true, workboard_enabled: true },
        api_version: 'v1',
      },
    },
    // The REAL contract (`MeetingListResponse`): `items`, not `meetings`.
    // A wrong shape crashes the page into its error boundary, where a
    // loose `getByRole('button', { name: /Chat/i })` still matches the
    // companion's « Ouvrir le chat avec LIA » — a test that passes for the
    // wrong reason.
    { url: '**/api/v1/meetings**', json: { items: [], total: 0, limit: 20, offset: 0 } },
    {
      url: '**/api/v1/meeting-templates**',
      json: { items: [], total: 0, limit: 50, offset: 0 },
    },
  ];
}

/**
 * Where each fact of the detail's header is drawn. A baseline is read on a zero-size
 * inline-block placed at the start of the text: with no line of its own, its bottom edge
 * sits on the baseline of the line it stands in.
 */
async function measureFactLines(page: Page) {
  return page
    .getByRole('main')
    .locator('header dl > div')
    .evaluateAll(rows =>
      rows.map(row => {
        const term = row.querySelector('dt');
        const word = term?.querySelector(':scope > span');
        const separator = word?.querySelector('span');
        const icon = term?.querySelector('svg');
        const value = row.querySelector('dd');
        if (!word || !separator || !icon || !value) throw new Error('a fact misses a part');
        const baselineOf = (host: Element) => {
          const probe = document.createElement('span');
          probe.style.cssText = 'display:inline-block;width:0;height:0';
          host.prepend(probe);
          const baseline = probe.getBoundingClientRect().bottom;
          probe.remove();
          return baseline;
        };
        const iconBox = icon.getBoundingClientRect();
        const wordBox = word.getBoundingClientRect();
        const valueBox = value.getBoundingClientRect();
        return {
          word: word.textContent ?? '',
          separatorShown: getComputedStyle(separator).display !== 'none',
          baselineGap: Math.abs(baselineOf(word) - baselineOf(value)),
          iconOffCentre: Math.abs(
            (iconBox.top + iconBox.bottom) / 2 - (wordBox.top + wordBox.bottom) / 2
          ),
          wordRight: wordBox.right,
          wordBottom: wordBox.bottom,
          valueLeft: valueBox.left,
          valueTop: valueBox.top,
        };
      })
    );
}

test.describe('the meetings list', () => {
  for (const width of [1280, 320]) {
    test(`searches beyond the first page and returns from detail at ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      const errors: string[] = [];
      page.on('pageerror', error => errors.push(error.message));
      const owner = await authenticate({ language: 'fr' });
      const rows = pagedMeetingTimeline();
      const target = { ...rows[22], title: 'Budget café international' };
      rows[22] = target;
      await mockApi([
        ...meetingRoutes(),
        ...meetingTimelineRoutes(owner, rows),
        { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
        {
          url: '**/api/v1/meetings?*',
          handler: async route => {
            const params = new URL(route.request().url()).searchParams;
            const q = params.get('q');
            const offset = Number(params.get('offset'));
            const selected = q === 'cafe' ? [target] : rows;
            await route.fulfill({
              json: {
                items: selected.slice(offset, offset + 20),
                total: selected.length,
                limit: 20,
                offset,
              },
            });
          },
        },
        {
          url: `**/api/v1/meetings/${target.id}`,
          json: meetingDetail({
            id: target.id,
            report: { title: target.title, participants: [], sections: [] },
            // A format whose value is longer than a phone's line, and the reason under it.
            template_name: 'Compte rendu de réunion',
            template_selection: 'auto',
            template_selection_reason:
              'Aucun autre modèle ne convenait mieux : le format par défaut s’applique.',
          }),
        },
      ]);
      await page.goto('/fr/dashboard/meetings?from=chat');
      await waitForHydration(page, TITLE);
      const search = page.getByRole('searchbox', { name: 'Rechercher dans les comptes rendus…' });
      await expect(search).toBeVisible();
      await expect(page.getByRole('link', { name: target.title, exact: true })).toHaveCount(0);
      await search.fill('cafe');
      const result = page.getByRole('link', { name: target.title, exact: true });
      await expect(result).toBeVisible();
      await expect(search).toBeFocused();
      await result.click();
      await expect(page).toHaveURL(new RegExp(`/meetings/${target.id}\\?q=cafe&from=chat$`));
      // The header names each fact with its icon, and the minutes' acts are short words whose
      // sentence waits on hover (owner request 2026-11-24).
      const facts = page.getByRole('main').locator('header dt');
      await expect(facts.first()).toBeVisible();
      for (const fact of await facts.all()) await expect(fact.locator('svg')).toHaveCount(1);
      // A fact's line (owner requests 2026-11-25 and 2026-11-26). On a phone: the word, the
      // language's separator, then the value at its right on the SAME baseline, the icon
      // centred on the word, a long value folding under its own start. From `sm`: no
      // separator, the value under its word.
      const factLines = await measureFactLines(page);
      expect(factLines.map(line => line.word)).toEqual(
        ['Date', 'Heure', 'Durée', 'Transcription', 'Coût', 'Format'].map(word => `${word}\u00a0: `)
      );
      for (const line of factLines) {
        expect(line.iconOffCentre, line.word).toBeLessThanOrEqual(1);
        if (width < 640) {
          expect(line.separatorShown, line.word).toBe(true);
          expect(line.baselineGap, line.word).toBeLessThanOrEqual(0.5);
          expect(line.valueLeft, line.word).toBeGreaterThan(line.wordRight);
        } else {
          expect(line.separatorShown, line.word).toBe(false);
          expect(line.valueTop, line.word).toBeGreaterThanOrEqual(line.wordBottom - 1);
        }
      }
      await page
        .getByRole('main')
        .locator('header dl')
        .screenshot({ path: testInfo.outputPath(`meeting-facts-${width}.png`) });
      for (const [name, hint] of [
        ['PDF', 'Télécharger le PDF'],
        ['Envoyer', "M'envoyer le compte rendu par e-mail"],
        ['Régénérer', 'Régénérer avec le même format'],
        ['Autre format', 'Changer le format…'],
      ]) {
        const act = page.getByRole('main').getByRole(name === 'PDF' ? 'link' : 'button', {
          name,
          exact: true,
        });
        await expect(act).toBeVisible();
        await expect(act).toHaveAttribute('title', hint);
      }
      await page.screenshot({
        path: testInfo.outputPath(`meeting-detail-${width}.png`),
        fullPage: true,
      });
      await page.getByRole('button', { name: 'Retour aux réunions', exact: true }).click();
      await expect(page).toHaveURL(/\/meetings\?q=cafe&from=chat$/);
      await expect(search).toHaveValue('cafe');
      await expect(result).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
      ).toBe(true);
      expect(errors).toEqual([]);
    });
  }

  for (const origin of ['', 'relations', 'https://evil.example.com']) {
    test(
      'has no previous-page link for origin ' + origin,
      async ({ page, authenticate, mockApi }) => {
        await authenticate({ language: 'fr' });
        await mockApi(meetingRoutes());
        await page.goto('/fr/dashboard/meetings?from=' + encodeURIComponent(origin));
        await waitForHydration(page, TITLE);
        const main = page.getByRole('main');
        await expect(main.getByRole('heading', { name: 'Réunions', exact: true })).toBeVisible();
        await expect(main.getByRole('button', { name: /^(Chat|Relations)$/ })).toHaveCount(0);
        await expect(main.getByRole('checkbox')).toHaveCount(0);
      }
    );
  }
});
