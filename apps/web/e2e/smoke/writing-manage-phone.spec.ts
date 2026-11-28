/**
 * The edit view's acts (owner request 2026-11-25). On a phone « Dupliquer » and « Archiver » are
 * entries of « Gérer », beside which the deletion stands alone, and an entry acts as its button
 * did; from `sm` they are buttons of their own and the menu does not repeat them.
 */
import { test, expect } from '../fixtures';
import { writingConfig } from '../fixtures/app-config';
import { writingEmptyAssists } from '../fixtures/writing';

const id = 'f78e36b2-f4a7-4d46-aa35-17e4be1af446';
const url = `**/api/v1/writing/${id}`;
const readUrl = new RegExp(`/api/v1/writing/${id}(?:\\?[^#]*)?$`);
const draft = {
  id,
  title: 'Journal de bord',
  format: 'md',
  revision: 3,
  created_at: '2026-11-22T10:00:00Z',
  updated_at: '2026-11-22T10:00:00Z',
  archived: false,
  has_original: false,
};

for (const width of [390, 1280]) {
  test(`a draft's « Dupliquer » and « Archiver » stand where a ${width}px screen reaches them`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    await authenticate({ language: 'fr' });
    const archived: unknown[] = [];
    await mockApi([
      writingConfig(true),
      ...writingEmptyAssists(url),
      { url: readUrl, method: 'GET', json: { document: draft, text: 'Un texte clair' } },
      { url: `${url}/exports`, method: 'GET', json: [] },
      { url: /\/api\/v1\/writing\?/, json: { documents: [], total: 0, page_size: 25 } },
      {
        url: `${url}/archive`,
        method: 'POST',
        handler: async route => {
          archived.push(route.request().postDataJSON());
          await route.fulfill({ json: { document: { ...draft, archived: true, revision: 4 } } });
        },
      },
    ]);
    await page.goto(`/fr/dashboard/writing/${id}`);
    const manage = page.getByRole('button', { name: 'Gérer', exact: true });
    await expect(manage).toBeVisible();
    const button = (name: string) => page.getByRole('button', { name, exact: true });
    await expect(button('Supprimer')).toBeVisible();
    // A phone has no button for the two acts; from `sm` each has its own.
    for (const name of ['Dupliquer', 'Archiver']) {
      if (width < 640) await expect(button(name)).toBeHidden();
      else await expect(button(name)).toBeVisible();
    }

    await manage.click();
    const menu = page.getByRole('menu');
    await expect(menu).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`writing-manage-${width}.png`) });
    const entry = (name: string) => menu.getByRole('menuitem', { name, exact: true });
    if (width < 640) {
      await expect(entry('Dupliquer')).toBeVisible();
      await entry('Archiver').click();
    } else {
      // The menu does not repeat what stands beside it.
      await expect(entry('Dupliquer')).toBeHidden();
      await expect(entry('Archiver')).toBeHidden();
      await page.keyboard.press('Escape');
      await button('Archiver').click();
    }
    // Either door sends the same command, fenced by the revision read.
    await expect.poll(() => archived).toHaveLength(1);
    expect(archived[0]).toMatchObject({ expected_revision: 3, archived: true });
    await expect(page).toHaveURL(/\/fr\/dashboard\/writing$/);
  });
}
