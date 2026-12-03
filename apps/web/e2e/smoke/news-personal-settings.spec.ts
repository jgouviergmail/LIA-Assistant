/**
 * The News settings as the application's other sections are drawn: titled panels, every
 * choice a list saved as it is made, no « Save » button, in two themes and enlarged text.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { newsPreferences, newsRoutes } from '../fixtures/news';
import { keepShot } from '../fixtures/evidence';
import { prepareTheme } from './overflow-report';

/** An overflow-hidden ancestor must not turn a green viewport check into clipped controls. */
async function assertUnclippedSettings(page: Page) {
  const clipped = await page.locator('#settings-section-news').evaluate(section =>
    [...section.querySelectorAll('button,label,legend,select,summary > span > span:first-child')]
      .filter(node => {
        const box = node.getBoundingClientRect();
        if (!box.width || !box.height) return false;
        if (node.tagName !== 'SELECT') {
          const range = document.createRange();
          range.selectNodeContents(node);
          if (
            [...range.getClientRects()].some(
              text => text.left < box.left - 1 || text.right > box.right + 1
            )
          )
            return true;
        }
        for (
          let parent = node.parentElement;
          parent && parent !== section;
          parent = parent.parentElement
        ) {
          const bounds = parent.getBoundingClientRect();
          if (box.left < bounds.left - 1 || box.right > bounds.right + 1) return true;
        }
        return false;
      })
      .map(node => node.textContent || node.getAttribute('id'))
  );
  expect(clipped).toEqual([]);
}

for (const width of [320, 1280]) {
  test(`News settings save each choice as it is made at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const theme = width === 320 ? 'dark' : 'light';
    await page.setViewportSize({ width, height: 900 });
    await prepareTheme(page, theme);
    await authenticate({ language: 'fr', theme, timezone: 'Europe/Paris' });
    const writes: unknown[] = [];
    await mockApi(newsRoutes(true, writes, true, true));
    await page.goto('/fr/dashboard/settings?section=news');
    const section = page.locator('#settings-section-news');
    // Six titled panels, one question each — the favourite categories a named group inside
    // theirs —; nothing waits for a « Save ».
    await expect(section.locator('fieldset > legend')).toHaveText([
      'Collecte',
      'Sources',
      'Sujets',
      'Catégories et publicité',
      'Mes catégories',
      'Assistance IA',
      'Conservation',
    ]);
    await expect(section.getByRole('button', { name: /Enregistrer/ })).toHaveCount(0);
    await keepShot(page, `news-settings-${theme}-${width}.png`, { fullPage: true });

    const retention = section.getByLabel('Garder les articles dans le flux pendant');
    await expect(retention).toHaveValue('30');
    await retention.focus();
    await retention.selectOption('90');
    await expect.poll(() => writes.length).toBe(1);
    await expect(retention).toHaveValue('90');
    await expect(retention).toBeFocused();
    await section.getByLabel('Nombre maximal de sujets').selectOption('20');
    await expect.poll(() => writes.length).toBe(2);
    const budget = section.getByLabel('Budget quotidien de News');
    await expect(budget.locator('option').first()).toHaveText('Aucune dépense');
    await budget.selectOption('0.5');
    await expect.poll(() => writes.length).toBe(3);
    await section.getByLabel('Actualisation', { exact: true }).selectOption('manual');
    await expect.poll(() => writes.length).toBe(4);
    const digest = section.getByRole('switch', { name: 'Écrire l’essentiel de mon flux' });
    await digest.focus();
    await page.keyboard.press('Space');
    await expect(digest).toBeChecked();
    await expect(digest).toBeFocused();
    await expect.poll(() => writes.length).toBe(5);
    // The technical bounds wait folded under Retention.
    await expect(section.getByLabel('Rythme des travaux de fond')).toHaveCount(0);
    await section.getByText('Réglages avancés', { exact: true }).click();
    await section.getByLabel('Ne pas réimporter un article expiré pendant').selectOption('180');
    await section.getByLabel('Rythme des travaux de fond').selectOption('30');
    await expect
      .poll(() => writes)
      .toEqual([
        { expected_version: 1, patch: { retention_days: 90 } },
        { expected_version: 2, patch: { topics_max: 20 } },
        { expected_version: 3, patch: { account_daily_eur: '0.5' } },
        { expected_version: 4, patch: { frequency_minutes: null } },
        { expected_version: 5, patch: { digest_enabled: true } },
        { expected_version: 6, patch: { tombstone_days: 180 } },
        { expected_version: 7, patch: { sweep_seconds: 30 } },
      ]);
    // What the articles are filed under and the advertising set aside: fourteen categories
    // to favour, in the server's order whatever the order of the presses.
    const favourites = section.getByRole('group', { name: 'Mes catégories' });
    await expect(favourites.getByRole('button')).toHaveCount(14);
    await favourites.getByRole('button', { name: 'Sport', exact: true }).click();
    await favourites.getByRole('button', { name: 'Politique', exact: true }).click();
    // Two presses leave as one save or as two, as the first one's answer falls: the server's
    // last word is the same.
    await expect
      .poll(() => writes.at(-1))
      .toMatchObject({ patch: { favourite_categories: ['politics', 'sport'] } });
    await expect(favourites.getByRole('button', { name: 'Sport', exact: true })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    const curation = section.getByRole('switch', { name: 'Écarter les publicités' });
    await curation.focus();
    await page.keyboard.press('Space');
    await expect(curation).toBeChecked();
    await expect(curation).toBeFocused();
    await expect.poll(() => writes.at(-1)).toMatchObject({ patch: { curation_enabled: true } });
    // The figure is written in the reader's language: its own thousands separator.
    await expect(section.getByText(/Jusqu’à 1.000 articles jugés par jour\./)).toBeVisible();
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '24px';
    });
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(
      false
    );
    await assertUnclippedSettings(page);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `news-personal-settings-${width}.png`, { fullPage: true });
  });
}

test('A refused News choice is put back and said, and the next one saves under the version read again', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr', timezone: 'Europe/Paris' });
  await mockApi(newsRoutes(true));
  const writes: { expected_version: number; patch: Record<string, unknown> }[] = [];
  // Another device wrote first: the server holds a newer version and another value.
  let server = { ...newsPreferences, retention_days: 60, version: 2 };
  await mockApi([
    {
      url: '**/api/v1/news/preferences',
      handler: async route => {
        if (route.request().method() !== 'PATCH') return route.fulfill({ json: server });
        const command = route.request().postDataJSON();
        writes.push(command);
        if (command.expected_version !== server.version)
          return route.fulfill({ status: 409, json: { detail: { code: 'NEWS_CONFLICT' } } });
        server = { ...server, ...command.patch, version: server.version + 1 };
        return route.fulfill({ json: server });
      },
    },
  ]);
  await page.goto('/fr/dashboard/settings?section=news');
  const retention = page
    .locator('#settings-section-news')
    .getByLabel('Garder les articles dans le flux pendant');
  await expect(retention).toHaveValue('60');
  // The page still believes version 2; a third device moves the server to 3.
  server = { ...server, retention_days: 14, version: 3 };
  await retention.focus();
  await retention.selectOption('90');
  await expect(
    page.getByText(
      'Ce réglage n’a pas pu être enregistré. La valeur affichée est celle qui est en vigueur.'
    )
  ).toBeVisible();
  await expect(retention).toHaveValue('14');
  await expect(retention).toBeFocused();
  await retention.selectOption('90');
  await expect(retention).toHaveValue('90');
  expect(writes).toEqual([
    { expected_version: 2, patch: { retention_days: 90 } },
    { expected_version: 3, patch: { retention_days: 90 } },
  ]);
});

for (const lng of ['en', 'fr', 'de', 'es', 'it', 'zh'] as const) {
  test(`News settings enlarged text stays whole in ${lng}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 320, height: 900 });
    await prepareTheme(page, 'dark');
    await authenticate({ language: lng, theme: 'dark', timezone: 'Europe/Paris' });
    await mockApi(newsRoutes(true, [], true, true));
    await page.goto(`/${lng}/dashboard/settings?section=news`);
    const section = page.locator('#settings-section-news');
    // Six panels, and the favourite categories named inside theirs: fourteen words that must
    // each hold in a phone's width at the largest text, in every language.
    await expect(section.locator('fieldset > legend')).toHaveCount(7);
    const advanced = section.locator('details > summary').last();
    await advanced.focus();
    await page.keyboard.press('Enter');
    // Collection, budget, retention, subjects, and the two technical bounds once unfolded.
    await expect(section.locator('select')).toHaveCount(6);
    await page.evaluate(() => {
      document.documentElement.style.fontSize = '24px';
    });
    await assertUnclippedSettings(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(
      false
    );
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `news-settings-${lng}-reflow.png`, { fullPage: true });
  });
}
