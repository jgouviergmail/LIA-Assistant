/**
 * A space switched in the list is re-read IN PLACE (owner report 2026-11-26:
 * « l'activation/désactivation d'un espace provoque le rafraîchissement visible
 * de la page et la perte de focus »).
 *
 * The cards stay mounted while the list is re-read, the switch keeps the
 * keyboard even when the server's order moves its card, a busy star keeps its
 * focus, and a space leaving the view hands the focus to its neighbour. jsdom
 * keeps a moved node focused where a browser blurs it, and runs no dialog
 * animation: this journey is the proof of the reorder and of the deletion.
 */
import { test, expect, waitForHydration, waitForMockGate, type MockRoute } from '../fixtures';
import type { Locator, Page } from '@playwright/test';
import type { RAGSpace } from '../../src/types/rag-spaces';

const STAMP = '2026-11-01T12:00:00Z';

function space(id: string, name: string, is_active: boolean): RAGSpace {
  return {
    id: `00000000-0000-4000-8000-0000000000${id}`,
    name,
    description: null,
    is_active,
    is_favorite: false,
    kind: null,
    document_count: 1,
    ready_document_count: 1,
    total_size: 10,
    created_at: STAMP,
    updated_at: STAMP,
  };
}

/** The server's order: by name, or the active ones first. */
function ordered(spaces: RAGSpace[], sort: string | null): RAGSpace[] {
  const byName = [...spaces].sort((a, b) => a.name.localeCompare(b.name));
  if (sort !== 'active') return byName;
  return [...byName.filter(item => item.is_active), ...byName.filter(item => !item.is_active)];
}

/** A stored list whose toggles, favorites and deletions behave like the API's. */
function knowledgeServer(initial: RAGSpace[]) {
  let spaces = initial;
  let reads = 0;
  let favoriteWrites = 0;
  const heldReads = Promise.withResolvers<void>();
  let holdReads = false;
  const heldFavorite = Promise.withResolvers<void>();
  let holdFavorite = false;
  const routes: MockRoute[] = [
    {
      url: '**/api/v1/rag-spaces*',
      handler: async (route, signal) => {
        reads += 1;
        if (holdReads && !(await waitForMockGate(heldReads.promise, signal))) return;
        const sort = new URL(route.request().url()).searchParams.get('sort');
        await route.fulfill({ json: { spaces: ordered(spaces, sort), total: spaces.length } });
      },
    },
    {
      url: '**/api/v1/rag-spaces/*/toggle',
      method: 'PATCH',
      handler: async route => {
        const id = new URL(route.request().url()).pathname.split('/').at(-2);
        spaces = spaces.map(item =>
          item.id === id ? { ...item, is_active: !item.is_active } : item
        );
        const is_active = spaces.find(item => item.id === id)?.is_active ?? false;
        await route.fulfill({ json: { id, is_active } });
      },
    },
    ...initial.map(
      (item): MockRoute => ({
        url: `**/api/v1/rag-spaces/${item.id}`,
        method: 'PATCH',
        handler: async (route, signal) => {
          favoriteWrites += 1;
          if (holdFavorite && !(await waitForMockGate(heldFavorite.promise, signal))) return;
          spaces = spaces.map(current =>
            current.id === item.id ? { ...current, is_favorite: !current.is_favorite } : current
          );
          await route.fulfill({ json: spaces.find(current => current.id === item.id) });
        },
      })
    ),
    ...initial.map(
      (item): MockRoute => ({
        url: `**/api/v1/rag-spaces/${item.id}`,
        method: 'DELETE',
        handler: async route => {
          spaces = spaces.filter(current => current.id !== item.id);
          await route.fulfill({ status: 204, body: '' });
        },
      })
    ),
  ];
  return {
    routes,
    reads: () => reads,
    favoriteWrites: () => favoriteWrites,
    /** Reads from now on wait for `releaseReads`: a re-read can be watched in flight. */
    holdReads: () => {
      holdReads = true;
    },
    releaseReads: () => heldReads.resolve(),
    holdFavorites: () => {
      holdFavorite = true;
    },
    releaseFavorites: () => heldFavorite.resolve(),
  };
}

/** Mark a node so a remount (a new node) and a blur can both be told. */
async function probe(page: Page, locator: Locator) {
  await locator.evaluate(element => {
    element.setAttribute('data-probe', 'held');
    element.addEventListener('focusout', () => {
      const held = element as HTMLElement;
      held.dataset.blurs = String(Number(held.dataset.blurs ?? '0') + 1);
    });
  });
  return {
    /** The very node that was probed holds the focus. */
    focused: () =>
      page.evaluate(() => {
        const held = document.querySelector('[data-probe="held"]');
        return held !== null && held === document.activeElement;
      }),
    blurs: () =>
      page.evaluate(() => {
        const held = document.querySelector<HTMLElement>('[data-probe="held"]');
        return Number(held?.dataset.blurs ?? '0');
      }),
  };
}

const others = (page: Page) => page.getByRole('region', { name: 'Other spaces', exact: true });
const card = (page: Page, name: string) =>
  others(page).getByRole('listitem').filter({ hasText: name });

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
});

test('a toggle keeps the card and its focused switch while the list is re-read', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const server = knowledgeServer([space('01', 'Alpha', false), space('02', 'Beta', false)]);
  await mockApi(server.routes);
  try {
    await page.goto('/en/dashboard/spaces');
    await waitForHydration(page, 'main');
    const toggle = card(page, 'Alpha').getByRole('switch');
    await toggle.focus();
    const held = await probe(page, toggle);
    const readsBefore = server.reads();
    server.holdReads();
    await page.keyboard.press('Space');

    // The confirmed state shows at once; the re-read for the server's order is held.
    await expect(toggle).toHaveAttribute('aria-checked', 'true');
    await expect.poll(server.reads).toBeGreaterThan(readsBefore);
    await expect(others(page).getByRole('list')).toHaveAttribute('aria-busy', 'true');
    await expect(card(page, 'Beta')).toBeVisible();
    expect(await held.focused()).toBe(true);

    server.releaseReads();
    await expect(others(page).getByRole('list')).not.toHaveAttribute('aria-busy');
    expect(await held.focused()).toBe(true);
    expect(await held.blurs()).toBe(0);
    await expect(page.getByText('Space "Alpha" activated.')).toBeVisible();
  } finally {
    server.releaseReads();
  }
});

test('the switch keeps the keyboard when the server order moves its card', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await authenticate();
  const server = knowledgeServer([
    space('01', 'Alpha', true),
    space('02', 'Beta', true),
    space('03', 'Gamma', true),
  ]);
  await mockApi(server.routes);
  await page.goto('/en/dashboard/spaces');
  await waitForHydration(page, 'main');
  await expect(card(page, 'Gamma')).toBeVisible();
  const readsBefore = server.reads();
  await page.getByRole('combobox', { name: 'Sort by', exact: true }).selectOption('active');
  // A new order is a new request: wait for its cards before taking hold of one.
  await expect.poll(server.reads).toBeGreaterThan(readsBefore);
  await expect(card(page, 'Gamma')).toBeVisible();
  const toggle = card(page, 'Alpha').getByRole('switch');
  await toggle.focus();
  const held = await probe(page, toggle);
  await page.keyboard.press('Space');

  // Deactivated, Alpha goes after the active spaces: React moves its node.
  await expect(others(page).getByRole('listitem').last()).toContainText('Alpha');
  await expect(toggle).toHaveAttribute('aria-checked', 'false');
  await expect.poll(held.focused).toBe(true);
  const blurs = await held.blurs();
  testInfo.annotations.push({
    type: 'browser blurs of the moved switch',
    description: String(blurs),
  });
  console.log(`moved switch: ${blurs} browser blur(s), focus given back to the same node`);
});

test('a space leaving the active view hands the focus on, the last one to the filter', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const server = knowledgeServer([space('01', 'Alpha', true), space('02', 'Beta', true)]);
  await mockApi(server.routes);
  await page.goto('/en/dashboard/spaces');
  await waitForHydration(page, 'main');
  const onlyActive = page.getByRole('button', { name: 'Active', exact: true });
  await onlyActive.click();
  await card(page, 'Alpha').getByRole('switch').focus();
  await page.keyboard.press('Space');
  await expect(card(page, 'Alpha')).toHaveCount(0);
  const beta = card(page, 'Beta').getByRole('switch');
  await expect(beta).toBeFocused();

  await page.keyboard.press('Space');
  await expect(card(page, 'Beta')).toHaveCount(0);
  await expect(onlyActive).toBeFocused();
});

test('a deleted space hands the focus to the next card once its dialog closes', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const server = knowledgeServer([space('01', 'Alpha', false), space('02', 'Beta', false)]);
  await mockApi(server.routes);
  await page.goto('/en/dashboard/spaces');
  await waitForHydration(page, 'main');
  await card(page, 'Alpha').getByRole('button', { name: 'Delete', exact: true }).click();
  const dialog = page.getByRole('alertdialog');
  await dialog.getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  await expect(card(page, 'Alpha')).toHaveCount(0);
  await expect(card(page, 'Beta').getByRole('link')).toBeFocused();
});

test('a busy star keeps its focus, takes one press, then follows its card', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const server = knowledgeServer([space('01', 'Alpha', false), space('02', 'Beta', false)]);
  server.holdFavorites();
  await mockApi(server.routes);
  try {
    await page.goto('/en/dashboard/spaces');
    await waitForHydration(page, 'main');
    const star = page.getByRole('button', { name: 'Add Alpha to favorites', exact: true });
    await star.focus();
    await page.keyboard.press('Space');
    // Busy, not disabled: `aria-disabled` refuses the press, the native attribute would blur it.
    await expect(star).toHaveAttribute('aria-busy', 'true');
    await expect(star).not.toHaveAttribute('disabled');
    await expect(star).toBeFocused();
    // The first write reached the server: the count is waited for, never read at once.
    await expect.poll(() => server.favoriteWrites()).toBe(1);
    await page.keyboard.press('Space');

    server.releaseFavorites();
    const favorites = page.getByRole('region', { name: 'Favorites', exact: true });
    await expect(favorites.getByText('Alpha', { exact: true })).toBeVisible();
    await expect(
      page.getByRole('button', { name: 'Remove Alpha from favorites', exact: true })
    ).toBeFocused();
    // The press made while busy wrote nothing, even late.
    expect(server.favoriteWrites()).toBe(1);
  } finally {
    server.releaseFavorites();
  }
});
