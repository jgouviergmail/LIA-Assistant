/**
 * The keys a person keeps for a skill or a plugin (owner request 2026-12-04, ADR-327 amendment),
 * in a real browser.
 *
 * - **A key is typed once and never shown again**: the request carries it to ITS skill, under
 *   the variable's name, with the host and the header; from then on the page holds where the key
 *   goes and its last characters, never the key.
 * - **The keyboard follows the press**: into the form drawn in place of what was pressed, back
 *   to what is drawn in the form's place, and on from a row that leaves holding it — from the
 *   icons of a wide screen and from the « ⋮ » menu of a phone alike.
 * - **A refusal of the server is said under the field it names**, and nothing is kept.
 * - **A plugin's keys are the plugin's**: typed once, asked of the plugin's own routes.
 * - **On a phone** the sheet stays within the screen, the form is brought into view, and no
 *   field is one iOS would zoom into.
 *
 * Hermetic: the keys' routes are an in-page store (`fixtures/skills.ts`); no server, no proxy
 * and no secret exists. The oracle is what is ASKED of the server, what the page says and where
 * the focus is — never a class name.
 */
import { test, expect, type MockRoute } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import {
  SKILLS_APP_CONFIG,
  skill,
  skillKeysApi,
  skillListing,
  type StoredSkillKey,
} from '../fixtures/skills';
import { scanPage } from '../a11y/scan';
import en from '../../locales/en/translation.json';
import type { InstalledPlugin } from '../../src/hooks/usePlugins';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';
import { expectNoZoomOnFocus } from './phone-lines';

const KEYS = en.settings.skills.keys;
/** A key nobody issued: long enough for the list to show its last characters. */
const SECRET = 'sk-journey-0123456789abcdef'; // gitleaks:allow

/** A sentence of the screen with its values, as the page writes it. */
function say(sentence: string, values: Record<string, string>): string {
  return sentence.replace(/{{(\w+)}}/g, (_, name: string) => values[name] ?? '');
}

const KEPT: StoredSkillKey = {
  name: 'NOTION_API_KEY',
  host: 'api.notion.com',
  header_name: 'Authorization',
  value_hint: 'cdef',
  updated_at: '2026-12-04T09:00:00Z',
};
const REPLACE_KEPT = say(KEYS.replace_aria, { name: KEPT.name });
const DELETE_KEPT = say(KEYS.delete_aria, { name: KEPT.name });
const ACTIONS_KEPT = say(en.common.actions_for, { name: KEPT.name });

const PLUGIN: InstalledPlugin = {
  id: 'p-1',
  name: 'acme.tools',
  description: 'Acme developer tools',
  version: '1.2.0',
  spec_version: '1.0.0',
  skill_names: ['summarize'],
  server_names: [],
  created_at: '2026-12-01T09:00:00Z',
  updated_at: '2026-12-01T09:00:00Z',
};

function settings(extra: MockRoute[]): MockRoute[] {
  return [
    { url: '**/api/v1/config', json: SKILLS_APP_CONFIG },
    { url: '**/api/v1/skills', method: 'GET', json: skillListing([skill('notes')]) },
    { url: '**/api/v1/plugins', method: 'GET', json: { plugins: [PLUGIN], total: 1 } },
    ...extra,
  ];
}

test.describe('the keys of a skill', () => {
  test('a key is typed once, sent to its skill, and never shown again', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const api = skillKeysApi('skills/id-notes');
    await authenticate({ language: 'en' });
    await mockApi(settings(api.routes));
    await page.goto('/en/dashboard/settings?section=skills');
    await page.getByText('My imported skills').click({ timeout: 20_000 });
    await page.getByRole('button', { name: 'Skill details: notes' }).click();
    const sheet = page.getByRole('dialog');
    await expect(sheet.getByText(KEYS.intro_skill)).toBeVisible();
    await expect(sheet.getByText(KEYS.empty)).toBeVisible();

    // The form is drawn in place of the button pressed, and takes the keyboard the button held.
    await sheet.getByRole('button', { name: KEYS.add }).click();
    const form = sheet.getByRole('form', { name: KEYS.add });
    await expect(form).toBeFocused();
    await form.getByLabel(KEYS.name_label).fill(KEPT.name);
    await form.getByLabel(KEYS.value_label, { exact: true }).fill(`  ${SECRET}  `);
    await form.getByLabel(KEYS.host_label).fill('api.notion.com');
    await expect(form.getByLabel(KEYS.header_label)).toHaveValue('Authorization');
    await keepShot(page, 'skill-keys-form-1280.png');
    await form.getByRole('button', { name: KEYS.save }).click();

    await expect.poll(() => api.calls.length, { timeout: 10_000 }).toBe(1);
    expect(api.calls[0]).toEqual({
      method: 'PUT',
      path: '/api/v1/skills/id-notes/keys/NOTION_API_KEY',
      body: { value: SECRET, host: 'api.notion.com', header_name: 'Authorization' },
    });
    await expect(page.getByText(KEYS.saved)).toBeVisible();
    const row = sheet.getByRole('listitem').filter({ hasText: KEPT.name });
    await expect(row).toContainText(
      say(KEYS.row_where, { host: 'api.notion.com', header: 'Authorization' })
    );
    await expect(row).toContainText(say(KEYS.row_hint, { hint: 'cdef' }));
    await expect(sheet.getByRole('button', { name: KEYS.add })).toBeFocused();
    // Never shown again: no text, no attribute and no field of the page holds the key.
    expect(await page.content()).not.toContain(SECRET);
    expect(
      await page.evaluate(() => [...document.querySelectorAll('input')].map(field => field.value))
    ).not.toContain(SECRET);
    await keepShot(page, 'skill-keys-row-1280.png');

    // Replacing starts from where the key goes — in place of its row, the name its own.
    await row.getByRole('button', { name: REPLACE_KEPT }).click();
    const replacement = sheet.getByRole('form', { name: REPLACE_KEPT });
    await expect(replacement).toBeFocused();
    // Replacing is not renaming: the name heads the form and is no field of it.
    await expect(replacement).toContainText(KEPT.name);
    await expect(replacement.getByLabel(KEYS.name_label)).toHaveCount(0);
    await expect(replacement.getByLabel(KEYS.value_label, { exact: true })).toHaveValue('');
    await expect(replacement.getByLabel(KEYS.host_label)).toHaveValue('api.notion.com');
    await replacement.getByRole('button', { name: en.common.cancel }).click();
    await expect(row.getByRole('button', { name: REPLACE_KEPT })).toBeFocused();
    expect(api.calls).toHaveLength(1);

    // The row leaves holding the keyboard: it is handed on, never dropped on the page.
    await row.getByRole('button', { name: DELETE_KEPT }).click();
    await expect.poll(() => api.calls.length, { timeout: 10_000 }).toBe(2);
    expect(api.calls[1]).toEqual({
      method: 'DELETE',
      path: '/api/v1/skills/id-notes/keys/NOTION_API_KEY',
      body: null,
    });
    await expect(sheet.getByText(KEYS.empty)).toBeVisible();
    await expect(sheet.getByRole('button', { name: KEYS.add })).toBeFocused();
  });

  test('a refusal of the server is said under the field it names, by the keyboard alone', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const api = skillKeysApi('skills/id-notes', {
      refuse: name => (name === 'HTTPS_PROXY' ? 'skill_key_name_reserved' : null),
    });
    await authenticate({ language: 'en' });
    await mockApi(settings(api.routes));
    await page.goto('/en/dashboard/settings?section=skills');
    await page.getByText('My imported skills').click({ timeout: 20_000 });
    await page.getByRole('button', { name: 'Skill details: notes' }).click();
    const sheet = page.getByRole('dialog');

    await sheet.getByRole('button', { name: KEYS.add }).focus();
    await page.keyboard.press('Enter');
    const form = sheet.getByRole('form', { name: KEYS.add });
    await expect(form).toBeFocused();
    // From the form itself, each Tab reaches the next field in the order they are read.
    await page.keyboard.press('Tab');
    await expect(form.getByLabel(KEYS.name_label)).toBeFocused();
    await page.keyboard.type('HTTPS_PROXY');
    await page.keyboard.press('Tab');
    await page.keyboard.type(SECRET);
    await page.keyboard.press('Tab');
    await page.keyboard.type('api.notion.com');
    // Enter in a field saves, as in any form.
    await page.keyboard.press('Enter');

    await expect(form.getByText(KEYS.errors.name_reserved)).toBeVisible();
    await expect(form.getByLabel(KEYS.name_label)).toHaveAttribute('aria-invalid', 'true');
    expect(api.calls).toHaveLength(1);
    // Nothing was kept, and what was typed is still there to correct.
    await expect(sheet.getByText(KEYS.empty)).toBeVisible();
    await expect(form.getByLabel(KEYS.host_label)).toHaveValue('api.notion.com');

    await form.getByLabel(KEYS.name_label).fill('NOTION_API_KEY');
    await expect(form.getByText(KEYS.errors.name_reserved)).toBeHidden();
    await page.keyboard.press('Enter');
    await expect(sheet.getByRole('listitem').filter({ hasText: 'NOTION_API_KEY' })).toBeVisible();
    expect(api.calls.map(call => call.path)).toEqual([
      '/api/v1/skills/id-notes/keys/HTTPS_PROXY',
      '/api/v1/skills/id-notes/keys/NOTION_API_KEY',
    ]);
  });

  for (const theme of ['light', 'dark'] as const) {
    test(`the sheet and its open form pass axe (${theme})`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await authenticate({ language: 'en', theme });
      await mockApi(settings(skillKeysApi('skills/id-notes', { kept: [KEPT] }).routes));
      await page.goto('/en/dashboard/settings?section=skills');
      await page.getByText('My imported skills').click({ timeout: 20_000 });
      await page.getByRole('button', { name: 'Skill details: notes' }).click();
      const sheet = page.getByRole('dialog');
      await expect(sheet.getByRole('listitem').filter({ hasText: KEPT.name })).toBeVisible();
      await sheet.getByRole('button', { name: KEYS.add }).click();
      await expect(sheet.getByRole('form', { name: KEYS.add })).toBeFocused();
      // A field left empty says so: the error's colours are scanned with the rest.
      await sheet.getByRole('button', { name: KEYS.save }).click();
      await expect(sheet.getByText(KEYS.errors.name_empty)).toBeVisible();

      const scan = await scanPage(
        page,
        testInfo,
        `/dashboard/settings#skills (keys, ${theme})`,
        '[role="dialog"]'
      );
      expect(scan.blocking, `axe violations, the keys of a skill:\n${scan.summary}`).toHaveLength(
        0
      );
      await keepShot(page, `skill-keys-error-1280-${theme}.png`);
    });
  }
});

test.describe('the keys of a plugin', () => {
  test('are typed once for all its skills, on the routes of the plugin', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const api = skillKeysApi('plugins/p-1', { kept: [KEPT] });
    await authenticate({ language: 'en' });
    await mockApi(settings(api.routes));
    await page.goto('/en/dashboard/settings?section=plugins');
    await awaitStyledPage(page, 'plugins');

    await page
      .getByRole('button', { name: say(KEYS.open_aria, { name: PLUGIN.name }), exact: true })
      .click();
    const dialog = page.getByRole('dialog', {
      name: say(KEYS.plugin_dialog_title, { name: PLUGIN.name }),
    });
    await expect(dialog.getByText(KEYS.intro_plugin)).toBeVisible();
    // The dialog names the panel: its own title is not drawn a second time.
    await expect(dialog.getByText(KEYS.title, { exact: true })).toHaveCount(0);
    await expect(dialog.getByRole('listitem').filter({ hasText: KEPT.name })).toBeVisible();
    expect(api.reads()).toBeGreaterThan(0);
    await keepShot(page, 'plugin-keys-1280.png');

    await dialog.getByRole('button', { name: KEYS.add }).click();
    const form = dialog.getByRole('form', { name: KEYS.add });
    await form.getByLabel(KEYS.name_label).fill('OPENAI_API_KEY');
    await form.getByLabel(KEYS.value_label, { exact: true }).fill(SECRET);
    await form.getByLabel(KEYS.host_label).fill('api.openai.com');
    await form.getByRole('button', { name: KEYS.save }).click();

    await expect.poll(() => api.calls.length, { timeout: 10_000 }).toBe(1);
    expect(api.calls[0]).toEqual({
      method: 'PUT',
      path: '/api/v1/plugins/p-1/keys/OPENAI_API_KEY',
      body: { value: SECRET, host: 'api.openai.com', header_name: 'Authorization' },
    });
    await expect(dialog.getByRole('listitem')).toHaveCount(2);
  });
});

test.describe('the keys on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('the sheet stays within the screen and the « ⋮ » keeps the keyboard', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const api = skillKeysApi('skills/id-notes', { kept: [KEPT] });
    await authenticate({ language: 'en' });
    await mockApi(settings(api.routes));
    await page.goto('/en/dashboard/settings?section=skills');
    await awaitStyledPage(page, 'skills @390px');
    await page.getByText('My imported skills').click({ timeout: 20_000 });
    await page.getByRole('button', { name: 'Skill details: notes' }).click();
    const sheet = page.getByRole('dialog');
    const row = sheet.getByRole('listitem').filter({ hasText: KEPT.name });
    await expect(row).toBeVisible();

    const box = await sheet.boundingBox();
    if (box === null) throw new Error('the sheet is not drawn');
    expect(box.x, 'the sheet starts inside the screen').toBeGreaterThanOrEqual(0);
    expect(box.x + box.width, 'the sheet ends inside the screen').toBeLessThanOrEqual(390);
    expect(box.y + box.height, 'the sheet is no taller than the screen').toBeLessThanOrEqual(844);
    await expectNoOverflow(page, 'skill sheet with its keys @390px');
    await keepShot(page, 'skill-keys-row-390.png');

    // The row's acts fold behind its own « ⋮ »: the form opened from the menu takes the
    // keyboard the menu held, in place of the row.
    await row.getByRole('button', { name: ACTIONS_KEPT }).click();
    await page.getByRole('menuitem', { name: KEYS.replace, exact: true }).click();
    const replacement = sheet.getByRole('form', { name: REPLACE_KEPT });
    await expect(replacement).toBeFocused();
    await expect(replacement).toBeInViewport();
    await expectNoZoomOnFocus(page);
    await expectNoOverflow(page, 'the form of a key @390px');
    await keepShot(page, 'skill-keys-form-390.png');
    await replacement.getByRole('button', { name: en.common.cancel }).click();
    await expect(row.getByRole('button', { name: ACTIONS_KEPT })).toBeFocused();

    await row.getByRole('button', { name: ACTIONS_KEPT }).click();
    await page.getByRole('menuitem', { name: KEYS.delete, exact: true }).click();
    await expect.poll(() => api.calls.length, { timeout: 10_000 }).toBe(1);
    expect(api.calls[0]).toEqual({
      method: 'DELETE',
      path: '/api/v1/skills/id-notes/keys/NOTION_API_KEY',
      body: null,
    });
    await expect(sheet.getByText(KEYS.empty)).toBeVisible();
    await expect(sheet.getByRole('button', { name: KEYS.add })).toBeFocused();

    // A new key's form is brought into view where the sheet scrolls.
    await sheet.getByRole('button', { name: KEYS.add }).click();
    const form = sheet.getByRole('form', { name: KEYS.add });
    await expect(form).toBeFocused();
    await expect(form).toBeInViewport();
    await expectNoOverflow(page, 'a new key @390px');
  });
});
