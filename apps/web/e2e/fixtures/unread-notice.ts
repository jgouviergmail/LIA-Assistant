/**
 * One unread notice (ADR-406): its bar sticks under the header, over whatever scrolls.
 *
 * What a link or a search opens on a page must stand clear of it. The anchor adds the
 * stacked bars (`--dashboard-bars-h`) to its margin, and only a browser can tell.
 */
import { expect, type Locator } from '@playwright/test';

import type { MockRoute } from './api-mock';
import { appConfig } from './app-config';
import { e2eIso } from './clock';

/** An instance that offers the banner, and an account with one notice to read. */
export const unreadNotice: MockRoute[] = [
  {
    url: '**/api/v1/config',
    json: {
      ...appConfig,
      features: { ...appConfig.features, notification_banner_enabled: true },
    },
  },
  {
    url: '**/api/v1/notifications/notices?*',
    json: {
      items: [
        {
          id: 'n1',
          event: 'reminder',
          created_at: e2eIso(-60_000),
          preview: 'Rappelle le plombier avant 18 h.',
          preview_truncated: false,
          sensitive: false,
          target: {
            kind: 'chat',
            conversation_id: '00000000-0000-4000-8000-0000000000c1',
            main: true,
            message_id: '00000000-0000-4000-8000-000000000101',
            message_created_at: e2eIso(-60_000),
          },
          snooze: null,
        },
      ],
      total: 1,
      as_of: e2eIso(),
    },
  },
];

/** The page has come to this title, which stands whole just under the notice. */
export async function expectOpenedUnderNotice(title: Locator, notice: Locator): Promise<void> {
  const gap = async () => {
    const [bar, heading] = await Promise.all([notice.boundingBox(), title.boundingBox()]);
    return bar && heading ? heading.y - (bar.y + bar.height) : Number.NaN;
  };
  await expect.poll(gap).toBeLessThan(120);
  expect(await gap()).toBeGreaterThanOrEqual(0);
  await expect(title).toBeInViewport({ ratio: 1 });
}
