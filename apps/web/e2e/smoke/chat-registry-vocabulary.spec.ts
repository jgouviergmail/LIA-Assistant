/**
 * Chat — the registry vocabulary from the API to the screen (native semantics lot 7).
 *
 * Hermetic: the API is mocked, and the answers are the card HTML the API itself renders
 * (`card_reference_corpus.json`, written by the backend's card renderers). Until lot 7 the
 * web declared fourteen of the API's item kinds and merged every item behind a type
 * assertion; it now reads them at the stream's door and at the history's against one
 * declaration held to the API's (`lib/registry-items.ts`). Proven in a real browser:
 *
 * 1. A live turn whose registry update carries a film and a broadcast, a kind a newer API
 *    would name and an entry that is no item: the answer's words are all on screen, and
 *    nothing breaks the page.
 * 2. An archived answer whose widgets hold the same mixture reads back the same way.
 *
 * No backend, model or paid provider is contacted.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';

import type { Route } from '@playwright/test';

import { test, expect, waitForHydration, chatRoutes, type MockRoute } from '../fixtures';

interface Reference {
  id: string;
  language: string;
  html: string;
}

const CORPUS: Reference[] = JSON.parse(
  readFileSync(
    path.join(
      __dirname,
      '../../../api/tests/unit/domains/agents/display/card_reference_corpus.json'
    ),
    'utf8'
  )
);

function cards(id: string): string {
  const reference = CORPUS.find(entry => entry.id === id && entry.language === 'fr');
  if (!reference) throw new Error(`no French ${id} in the card corpus`);
  return reference.html;
}

const META = { source: 'media', timestamp: '2026-11-30T09:00:00Z' };
/** A film and a broadcast, a kind this version does not know, and an entry that is no item. */
const MIXED_ITEMS = {
  film_1: { id: 'film_1', type: 'FILM', payload: { title: 'Matrix' }, meta: META },
  broadcast_1: { id: 'broadcast_1', type: 'BROADCAST', payload: { title: 'Journal' }, meta: META },
  hologram_1: { id: 'hologram_1', type: 'HOLOGRAM', payload: { title: 'Future' }, meta: META },
  broken: { id: 'broken', type: 'FILM' },
};

const NL = String.fromCharCode(10);
const sse = (chunks: Record<string, unknown>[]): string =>
  chunks.map(chunk => `data: ${JSON.stringify(chunk)}${NL}${NL}`).join('');

function streamAnswering(html: string): MockRoute {
  return {
    url: '**/api/v1/agents/chat/stream',
    method: 'POST',
    handler: async (route: Route) => {
      await route.fulfill({
        status: 200,
        contentType: 'text/event-stream',
        body: sse([
          { type: 'registry_update', content: '', metadata: { items: MIXED_ITEMS, count: 4 } },
          { type: 'token', content: html, metadata: null },
          { type: 'done', content: '', metadata: null },
        ]),
      });
    },
  };
}

function archived(html: string): MockRoute {
  return {
    url: '**/api/v1/conversations/me/messages*',
    json: {
      messages: [
        {
          id: '00000000-0000-4000-8000-0000000007a1',
          role: 'assistant',
          content: html,
          message_metadata: { widgets: MIXED_ITEMS },
          created_at: '2026-11-30T09:00:00Z',
          tokens_in: null,
          tokens_out: null,
          tokens_cache: null,
          cost_eur: null,
          google_api_requests: null,
          stt_provider: null,
        },
      ],
      conversation_id: '00000000-0000-4000-8000-0000000000ff',
      total_count: 1,
      has_more: false,
      next_cursor: null,
    },
  };
}

/** chatRoutes with one of its routes replaced by ours (the first match wins). */
function routesWith(...replacements: MockRoute[]): MockRoute[] {
  const urls = new Set(replacements.map(route => route.url));
  return [...replacements, ...chatRoutes([]).filter(route => !urls.has(route.url))];
}

test.describe('the registry vocabulary, from the API to the screen (native semantics lot 7)', () => {
  test('a live answer keeps every word whatever the kinds of its items', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await authenticate();
    await mockApi(routesWith(streamAnswering(cards('films') + cards('broadcasts'))));
    await page.goto('/fr/dashboard/chat');
    await waitForHydration(page);

    const composer = page.locator('textarea');
    await composer.fill('Quels films ce soir ?');
    await composer.press('Enter');

    for (const fact of [
      'Matrix',
      'Keanu Reeves',
      'Les Enfants du paradis',
      'Le Bureau des légendes',
    ]) {
      await expect(page.getByText(fact, { exact: false }).first()).toBeVisible();
    }
    expect(errors).toEqual([]);
  });

  test('an archived answer reads back the same way', async ({ page, authenticate, mockApi }) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await authenticate();
    await mockApi(routesWith(archived(cards('broadcasts') + cards('films'))));
    await page.goto('/fr/dashboard/chat');
    await waitForHydration(page);

    for (const fact of ['Le Bureau des légendes', 'Journal de la nuit', 'Matrix', 'TMDB']) {
      await expect(page.getByText(fact, { exact: false }).first()).toBeVisible();
    }
    expect(errors).toEqual([]);
  });
});
