/**
 * The settings rail — master-detail navigation, desktop and drill-down.
 *
 * Unit tests pin what the rail renders (model, gates, aria-current, which group
 * is folded and what unfolds it). Only a browser proves the rest of the contract:
 *
 *  - on desktop the rail and the pane are visible TOGETHER, the rail stays
 *    available once the page is scrolled (sticky), and picking an entry swaps
 *    the pane without losing the rail;
 *  - the groups are folded on arrival (owner request 2026-12-23) and a band
 *    opens its rows under a pointer AND under the keyboard — a `<summary>`'s
 *    Enter and Space are the browser's, which jsdom does not play — while a
 *    folded row takes neither the pointer nor the Tab key;
 *  - below `lg` the rail IS the landing screen, a pick replaces it with the
 *    pane, and the back control returns to the rail — the drill-down pattern
 *    a phone reader expects — with the keyboard where it was;
 *  - a superuser gets the administration block; nobody else does.
 */
import { test, expect, openSettingsGroup, settingsGroupBand, type MockRoute } from '../fixtures';
import { label } from '../fixtures/capability-doors';
import { keepShot } from '../fixtures/evidence';

const ROUTES: MockRoute[] = [
  { url: /\/api\/v1\/connectors(?:\?fresh=true)?$/, json: { connectors: [] } },
  { url: '**/api/v1/scheduled-actions**', json: { actions: [], total: 0 } },
  { url: '**/api/v1/usage/**', json: {} },
];

/** French labels — the suite runs in `fr`. */
const NAV_LABEL = 'Sections des réglages';
const BACK_LABEL = 'Retour aux réglages';
const PERSONALIZATION = label('settings.groups.personalization');
const NOTIFICATIONS_GROUP = label('settings.groups.notifications_communication');
const SECURITY_GROUP = label('settings.groups.security');
const NOTIFICATIONS = label('settings.notifications.title');
const VOICE_MODE = label('settings.voice_mode.title');

const APPEARS = 20_000;
const APPEARS_COLD = 60_000;

test.describe('settings rail — desktop', () => {
  test('shows the rail beside the overview, folded, and swaps the pane on a pick', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings');

    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(nav).toBeVisible({ timeout: APPEARS_COLD });
    // The overview cards carry the descriptions the rail does not.
    await expect(page.getByRole('heading', { level: 2, name: 'Personnalisation' })).toBeVisible();

    // On arrival the rail shows its bands and no row at all.
    await expect(settingsGroupBand(nav, PERSONALIZATION)).toBeVisible();
    await expect(settingsGroupBand(nav, SECURITY_GROUP)).toBeVisible();
    await expect(nav.locator('details[open]')).toHaveCount(0);
    await expect(nav.getByRole('button')).toHaveCount(0);
    // Every band stands on ONE line, as before it could fold: the chevron takes none of the
    // label's room. « Notifications & Communication » is the tightest of them beside the pane.
    const heights = await nav
      .locator('summary')
      .evaluateAll(bands => bands.map(band => Math.round(band.getBoundingClientRect().height)));
    expect(heights.length).toBeGreaterThan(1);
    expect(new Set(heights).size, `band heights: ${heights.join(', ')}`).toBe(1);
    await keepShot(page, 'settings-rail-desktop-folded.png');

    await openSettingsGroup(nav, PERSONALIZATION);
    // One group opened, the others as they were.
    await expect(nav.locator('details[open]')).toHaveCount(1);
    await expect(nav.getByRole('button', { name: NOTIFICATIONS, exact: true })).toBeHidden();
    await keepShot(page, 'settings-rail-desktop-one-open.png');

    await nav.getByRole('button', { name: 'Apparence' }).click();
    await expect(page.locator('#settings-section-theme')).toBeVisible({ timeout: APPEARS });
    // The rail survives the pick (desktop keeps both halves)…
    await expect(nav).toBeVisible();
    // …and states the active entry.
    await expect(nav.getByRole('button', { name: 'Apparence' })).toHaveAttribute(
      'aria-current',
      'true'
    );
    // Master-detail: exactly one section mounted.
    await expect(page.locator('[id^="settings-section-"]')).toHaveCount(1);
    expect(new URL(page.url()).searchParams.get('section')).toBe('theme');
    await keepShot(page, 'settings-rail-desktop-section.png');
  });

  test('a band answers the keyboard, and a folded row takes no Tab', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings');

    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(nav).toBeVisible({ timeout: APPEARS_COLD });
    const first = settingsGroupBand(nav, PERSONALIZATION);
    const second = settingsGroupBand(nav, NOTIFICATIONS_GROUP);
    const language = nav.getByRole('button', { name: label('settings.language.title') });

    // Folded, the keyboard walks from band to band: no row of a closed group is a stop.
    await first.focus();
    await page.keyboard.press('Tab');
    await expect(second).toBeFocused();

    await first.focus();
    await page.keyboard.press('Enter');
    await expect(language).toBeVisible();
    // The band keeps the keyboard, and the next stop is now the group's first row.
    await expect(first).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(language).toBeFocused();

    await first.focus();
    await page.keyboard.press('Space');
    await expect(language).toBeHidden();
    await expect(first).toBeFocused();
  });

  test('unfolds the group of a section reached by a link, and lets the reader fold it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings?section=notifications');

    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(page.locator('#settings-section-notifications')).toBeVisible({
      timeout: APPEARS_COLD,
    });
    // « You are here » is never behind a fold: the row shows, and it alone is unfolded.
    const row = nav.getByRole('button', { name: NOTIFICATIONS, exact: true });
    await expect(row).toBeVisible();
    await expect(row).toHaveAttribute('aria-current', 'true');
    await expect(nav.locator('details[open]')).toHaveCount(1);
    await expect(nav.getByRole('button', { name: 'Apparence' })).toBeHidden();

    // The reader folds it: it stays folded while the same section is shown…
    await settingsGroupBand(nav, NOTIFICATIONS_GROUP).click();
    await expect(row).toBeHidden();
    await expect(nav.locator('details[open]')).toHaveCount(0);

    // …and a section picked in another group opens that group, not this one.
    await openSettingsGroup(nav, PERSONALIZATION);
    await nav.getByRole('button', { name: 'Apparence' }).click();
    await expect(page.locator('#settings-section-theme')).toBeVisible({ timeout: APPEARS });
    await expect(row).toBeHidden();
    await expect(nav.locator('details[open]')).toHaveCount(1);
  });

  test('states on the overview what each section currently holds', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings');

    // The shell fixture answers one live capability (memory, 12) and one
    // dormant (connectors) — both states of the line, from ONE aggregate.
    const memories = page.getByRole('button', { name: /^Mémoire/ }).last();
    await expect(memories).toContainText('12', { timeout: APPEARS_COLD });

    const connectors = page.getByRole('button', { name: /^Mes connecteurs/ }).last();
    await expect(connectors).toContainText('À configurer');

    // A section the aggregate says nothing about claims nothing.
    await expect(page.getByRole('button', { name: /^Apparence/ }).last()).not.toContainText(
      'À configurer'
    );
  });

  test('keeps the rail reachable once the page is scrolled', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings');

    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(nav).toBeVisible({ timeout: APPEARS_COLD });

    // The overview is long enough to scroll; the sticky rail must follow.
    await page.mouse.wheel(0, 3000);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(500);

    const box = await nav.boundingBox();
    expect(box, 'rail must stay in the viewport').not.toBeNull();
    expect(box!.y, 'rail must stick below the dashboard header').toBeGreaterThanOrEqual(0);
    await expect(nav).toBeVisible();
  });

  test('shows the administration block to a superuser only', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr', is_superuser: true });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings');

    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(nav).toBeVisible({ timeout: APPEARS_COLD });
    await expect(nav.getByText('Administration', { exact: true })).toBeVisible();

    // The rail shows the compact title; the full name stays a search keyword.
    await openSettingsGroup(nav, label('settings.groups.users_access'));
    await nav.getByRole('button', { name: 'Admin. des utilisateurs' }).click();
    await expect(page.locator('#settings-section-admin-users')).toBeVisible({ timeout: APPEARS });
  });

  test('hides the administration block from a regular account', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings');

    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(nav).toBeVisible({ timeout: APPEARS_COLD });
    await expect(nav.getByText('Administration', { exact: true })).toHaveCount(0);
    await expect(settingsGroupBand(nav, label('settings.groups.users_access'))).toHaveCount(0);
  });
});

test.describe('settings rail — drill-down below lg', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('the rail is the landing, a pick opens the pane, back returns', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings');

    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(nav).toBeVisible({ timeout: APPEARS_COLD });
    // The overview cards are a desktop surface: on a phone the rail IS the
    // landing (asserted through the personalization heading of the overview).
    await expect(page.getByRole('heading', { level: 2, name: 'Personnalisation' })).toBeHidden();
    // Folded, the landing is the bands alone: no row shows until a band is pressed.
    await expect(nav.getByRole('button')).toHaveCount(0);
    await keepShot(page, 'settings-rail-phone-folded.png');

    const band = await openSettingsGroup(nav, PERSONALIZATION);
    // A band is the first thing a finger meets: the height of a row, never less.
    expect((await band.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await keepShot(page, 'settings-rail-phone-one-open.png');
    const row = nav.getByRole('button', { name: 'Apparence' });
    // Picked from the KEYBOARD: the way back owes a keyboard its place, and a pointer leaves
    // none to come back to on WebKit, where a press does not focus a button.
    await row.focus();
    await page.keyboard.press('Enter');

    // Drill-down: the pane takes the screen, the rail leaves it.
    await expect(page.locator('#settings-section-theme')).toBeVisible({ timeout: APPEARS });
    await expect(nav).toBeHidden();

    const back = page.getByRole('button', { name: BACK_LABEL });
    await expect(back).toBeVisible();
    await back.click();

    await expect(nav).toBeVisible();
    // The reader comes back where they were: the group still open, the keyboard on the row.
    await expect(row).toBeVisible();
    await expect(row).toBeFocused();
    await expect(page.locator('[id^="settings-section-"]')).toHaveCount(0);
    await expect
      .poll(async () => new URL(page.url()).searchParams.get('section'), { timeout: 10_000 })
      .toBeNull();
  });

  test('a deep link lands straight on the pane, and its way back on a rail that shows it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard/settings?section=voice-mode');

    await expect(page.locator('#settings-section-voice-mode')).toBeVisible({
      timeout: APPEARS_COLD,
    });
    const nav = page.getByRole('navigation', { name: NAV_LABEL });
    await expect(nav).toBeHidden();
    const back = page.getByRole('button', { name: BACK_LABEL });
    await expect(back).toBeVisible();

    await back.click();

    // No row was pressed to come here: the keyboard lands on the rail's first band, a
    // control a browser can focus (a row of a folded group is not), and the group of the
    // section just left is the one unfolded.
    await expect(nav).toBeVisible();
    await expect(settingsGroupBand(nav, PERSONALIZATION)).toBeFocused();
    await expect(nav.getByRole('button', { name: VOICE_MODE, exact: true })).toBeVisible();
    await expect(nav.locator('details[open]')).toHaveCount(1);
  });
});
