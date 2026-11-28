/**
 * A knowledge space's header (owner directive 2026-11-11, reports 2026-11-25 and 2026-11-26): its
 * title's line is ONE line on every screen, the name being what yields, truncated, never broken
 * across lines nor cut by a hyphen; the switch and the two icon buttons stand level with the
 * name, at the card's right edge, the same space between their three drawings; the count of
 * documents reads on one line under it.
 */
import type { Page } from '@playwright/test';

import { test, expect, idleNotificationStream, waitForHydration } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import type { RAGSpaceDetail } from '../../src/types/rag-spaces';

const SPACE_ID = '00000000-0000-4000-8000-00000000bb01';

function space(name: string, description: string | null): RAGSpaceDetail {
  return {
    id: SPACE_ID,
    name,
    description,
    is_active: true,
    is_favorite: false,
    kind: null,
    document_count: 128,
    ready_document_count: 128,
    total_size: 128 * 1024 * 300,
    created_at: '2026-11-09T10:00:00Z',
    updated_at: '2026-11-09T10:00:00Z',
    documents: [],
    active_drive: null,
    drive_sources: [],
    mail_sources: [],
  };
}

/** Where the header's parts are drawn. */
async function measureHeader(page: Page, name: string) {
  const title = page.getByRole('main').getByRole('heading', { name, exact: true });
  await expect(title).toBeVisible();
  return title.evaluate(heading => {
    const row = heading.parentElement;
    const card = row?.parentElement;
    const toggle = row?.querySelector('[role="switch"]');
    const glyphs = [...(row?.querySelectorAll('button:not([role="switch"]) svg') ?? [])];
    const count = card?.querySelector('span.whitespace-nowrap');
    if (!row || !card || !toggle || glyphs.length !== 2 || !count) {
      throw new Error('the header misses a part');
    }
    const style = getComputedStyle(card);
    const box = (node: Element) => node.getBoundingClientRect();
    const middle = (node: Element) => (box(node).top + box(node).bottom) / 2;
    const [pencil, bin] = glyphs;
    return {
      titleLines: Math.round(
        box(heading).height / parseFloat(getComputedStyle(heading).lineHeight)
      ),
      clipped: heading.scrollWidth > heading.clientWidth,
      ellipsis: getComputedStyle(heading).textOverflow,
      titleMiddle: middle(heading),
      controlMiddles: [toggle, pencil, bin].map(middle),
      gaps: [box(pencil).left - box(toggle).right, box(bin).left - box(pencil).right],
      binRight: box(bin).right,
      contentRight: box(card).right - parseFloat(style.paddingRight),
      countLines: count.getClientRects().length,
      overflows: document.documentElement.scrollWidth > window.innerWidth,
    };
  });
}

const NAMES = [
  ['short', 'Contrats', null],
  [
    'long',
    'Contrats et factures du cabinet',
    'Tout ce que LIA peut citer sur les contrats, les factures et les échanges avec le cabinet.',
  ],
] as const;

for (const [label, name, description] of NAMES) {
  for (const width of [1280, 390, 360, 320]) {
    test(`a space's header holds its ${label} name and its controls on one line at ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      await authenticate({ language: 'fr' });
      const detail = space(name, description);
      await mockApi([
        idleNotificationStream,
        { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
        { url: '**/api/v1/config', json: appConfig },
        { url: '**/api/v1/rag-spaces', json: { spaces: [detail], total: 1 } },
        { url: '**/api/v1/rag-spaces?*', json: { spaces: [detail], total: 1 } },
        { url: `**/api/v1/rag-spaces/${SPACE_ID}`, json: detail },
      ]);
      await page.goto(`/fr/dashboard/spaces/${SPACE_ID}`);
      await waitForHydration(page, 'main');
      const header = await measureHeader(page, name);
      await page.screenshot({ path: testInfo.outputPath(`space-${label}-${width}.png`) });

      // One line, whatever the name: what does not fit yields at its end, with an ellipsis.
      expect(header.titleLines).toBe(1);
      expect(header.ellipsis).toBe('ellipsis');
      // A name that fits is read whole: the short one from 360px, both on a desktop.
      if (width >= 1280 || (label === 'short' && width >= 360)) {
        expect(header.clipped).toBe(false);
      }
      // The three controls share one middle, the name's, at every width.
      for (const middle of header.controlMiddles) {
        expect(Math.abs(middle - header.titleMiddle)).toBeLessThanOrEqual(1);
      }
      // The same space between the three drawings, the last one on the card's content edge.
      expect(Math.abs(header.gaps[0] - header.gaps[1])).toBeLessThanOrEqual(1);
      expect(Math.abs(header.binRight - header.contentRight)).toBeLessThanOrEqual(1);
      expect(header.countLines).toBe(1);
      expect(header.overflows).toBe(false);
    });
  }
}
