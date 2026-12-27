/**
 * The notebook of the model that lives in an account, in that account's own settings (spec
 * 2026-12-22). Hermetic: the account is mocked, every other API call dies on the catch-all.
 *
 * What only a browser proves, with the real sentences:
 *  - an account a model lives in finds its notebook in the settings' list and reads it, word for
 *    word, under the numbers the model knows its notes by;
 *  - an account nobody but its person uses is offered no notebook, and asks for none;
 *  - a long note, an address with no space in it included, stays inside the narrowest phone.
 */
import type { Page } from '@playwright/test';

import { scanPage } from '../a11y/scan';
import { test, expect, unfoldSettingsRail, type MockRoute } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { READING_LANGUAGES, residentServer, routeLanguage, wordsOf } from '../fixtures/residents';
import { squeezedBoxes } from '../fixtures/squeezed-boxes';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

const KEYS = 'settings.resident_notebook';

const NOTES = [
  'Le mardi, les demandes arrivent avant 9 h : regarder la boîte en premier.',
  'À vérifier demain :\n- le compte rendu envoyé à Fanny\n- <b>pas de balise ici</b>, c’est du texte',
  'https://intranet.example.org/projets/atlas/2026/12/comptes-rendus/reunion-de-lancement-et-suivi.html',
];

/** The routes of an account, and how often its notebook was asked for. */
function account(livedIn: boolean): { routes: MockRoute[]; asked: () => number } {
  let reads = 0;
  // The first route is the instance's configuration: it has such accounts.
  const [config] = residentServer([]).routes;
  return {
    asked: () => reads,
    routes: [
      config,
      { url: '**/api/v1/residents/me', json: { lived_in: livedIn } },
      {
        url: '**/api/v1/residents/me/notebook',
        handler: route => {
          reads += 1;
          return livedIn
            ? route.fulfill({
                json: {
                  notes: NOTES.map((text, index) => ({ number: index + 1, text })),
                  size: 1_284,
                  limit: 20_000,
                },
              })
            : route.fulfill({ status: 404, json: { detail: 'Not Found' } });
        },
      },
    ],
  };
}

/** The settings' own list of sections, every group unfolded. */
async function settingsRail(page: Page, language: string) {
  const rail = page.getByRole('navigation', {
    name: wordsOf(language)('settings.shell.nav_label'),
  });
  await unfoldSettingsRail(rail);
  return rail;
}

test('an account a model lives in finds its notebook, and reads it word for word', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  const fr = wordsOf('fr');
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'fr' });
  await mockApi(account(true).routes);
  await page.goto('/fr/dashboard/settings');
  const rail = await settingsRail(page, 'fr');
  await rail.getByText(fr(`${KEYS}.title`), { exact: true }).click();

  const section = page.locator('#settings-section-resident-notebook');
  await expect(section).toBeVisible();
  await awaitStyledPage(page, 'notebook');
  const notes = section.getByRole('list', { name: fr(`${KEYS}.title`) }).getByRole('listitem');
  await expect(notes).toHaveCount(NOTES.length);
  for (const [index, text] of NOTES.entries()) {
    // Text, never markup: a tag the model wrote is read as it wrote it.
    expect(await notes.nth(index).evaluate(node => node.textContent)).toBe(text);
  }
  await expect(section.locator('b')).toHaveCount(0);
  await expect(section).toContainText('1 284');
  // It is read, never written: no field, no button.
  await expect(section.getByRole('textbox')).toHaveCount(0);
  await expect(section.getByRole('button')).toHaveCount(0);
  await keepShot(page, 'notebook-desk.png');
  const { blocking, summary } = await scanPage(
    page,
    testInfo,
    'resident-notebook',
    '#settings-section-resident-notebook'
  );
  expect(blocking, summary).toEqual([]);
});

test('an account nobody but its person uses is offered no notebook and asks for none', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const fr = wordsOf('fr');
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'fr' });
  const { routes, asked } = account(false);
  await mockApi(routes);
  await page.goto('/fr/dashboard/settings');

  const rail = await settingsRail(page, 'fr');
  await expect(rail.getByRole('listitem').first()).toBeVisible();
  await expect(rail.getByText(fr(`${KEYS}.title`), { exact: true })).toHaveCount(0);

  // Its address, followed anyway, opens on nothing of a notebook.
  await page.goto('/fr/dashboard/settings?section=resident-notebook');
  await settingsRail(page, 'fr');
  await expect(page.locator('#settings-section-resident-notebook')).toHaveCount(0);
  await keepShot(page, 'notebook-absent-desk.png');
  expect(asked()).toBe(0);
});

for (const language of READING_LANGUAGES) {
  test(`its notes stay inside the narrowest phone (${language})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 320, height: 720 });
    await prepareTheme(page, 'dark');
    await authenticate({ language, theme: 'dark', font_size: 20 });
    await mockApi(account(true).routes);
    await page.goto(`/${routeLanguage(language)}/dashboard/settings?section=resident-notebook`);

    const section = page.locator('#settings-section-resident-notebook');
    await expect(section.getByRole('listitem')).toHaveCount(NOTES.length, { timeout: 30_000 });
    await awaitStyledPage(page, `notebook ${language}`);
    expect(await squeezedBoxes(section)).toEqual([]);
    await expectNoOverflow(page, `notebook, 320 px, ${language}`);
    await keepShot(page, `notebook-${language}-320.png`, { fullPage: true });
  });
}
