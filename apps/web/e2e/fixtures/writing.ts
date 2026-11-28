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
