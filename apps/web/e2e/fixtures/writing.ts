import type { Locator } from '@playwright/test';
import type { MockRoute } from './api-mock';

export function writingEmptyAssists(url: string): MockRoute[] {
  return [
    { url: `${url}/assists`, method: 'GET', json: [] },
    { url: `${url}/proposals`, method: 'GET', json: [] },
    {
      url: /\/api\/v1\/writing\/[^/]+\/assists\/usage(?:\?|$)/,
      method: 'GET',
      json: {
        items: [],
        total: 0,
        page_size: 25,
        measured: 0,
        pending: 0,
        totals: { tokens: 0, cost_eur: '0' },
      },
    },
  ];
}

/**
 * The counter of the walk through a version's changes. The engine announces to screen readers
 * in a status region of its own inside the same panel (`data-sd-announcer-region`, SuperDoc
 * 2.40): the walk is the panel's other status.
 */
export function changeWalk(changes: Locator): Locator {
  return changes
    .getByRole('status')
    .and(changes.page().locator(':not([data-sd-announcer-region])'));
}
