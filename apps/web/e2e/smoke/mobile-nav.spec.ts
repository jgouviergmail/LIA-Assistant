/**
 * Mobile navigation through the logo (A2).
 *
 * Below `md` the header's `<nav>` is hidden. Until now nothing replaced it: on
 * a phone, from the chat, the dashboard was reachable through the logo and no
 * other page at all — settings and help required typing a URL.
 *
 * Only a browser can prove this, because the whole defect lives in a media
 * query: a component test renders both forms at once and sees nothing wrong.
 * What is asserted here is the exclusivity (exactly one logo affordance at any
 * width) and the journey (open the menu, land on the page).
 */
import { test, expect, briefingCardsMock, unfoldSettingsRail, type MockRoute } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';

const ROUTES: MockRoute[] = [
  briefingCardsMock,
  {
    url: '**/api/v1/briefing/text',
    method: 'POST',
    json: {
      greeting: 'Bonjour',
      synthesis: null,
      generated_at: null,
      llm_usage: null,
      reused: false,
      state: 'ready',
    },
  },
  { url: '**/api/v1/usage/**', json: {} },
];

/**
 * What the logo's menu lists here, folded (owner, 2026-12-02): a rubric this instance
 * offers ONE door of is that door (the weather, alone of what informs), and a rubric
 * with several is one folded entry (the workboard and the knowledge spaces under
 * « Documenter », the practice pages under « S’entraîner »).
 */
const DESTINATIONS_OFFERED = [
  'Accueil',
  'Chat',
  'Relations',
  'Météo',
  'Documenter',
  'S’entraîner',
  'Alertes',
  'Réglages',
  'Aide',
];

const PHONE = { width: 390, height: 800 };
const DESKTOP = { width: 1280, height: 900 };

test.describe('mobile navigation', () => {
  test('the logo opens every destination on a phone', async ({ page, authenticate, mockApi }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.setViewportSize(PHONE);
    await page.goto('/fr/dashboard/chat');

    const trigger = page.getByRole('button', { name: 'Menu' });
    await expect(trigger, 'the logo must be an entry point on a phone').toBeVisible({
      timeout: 30_000,
    });
    await trigger.click();

    await expect(page.getByRole('menuitem')).toHaveText(DESTINATIONS_OFFERED);

    // And the journey actually completes.
    await page.getByRole('menuitem', { name: /Réglages/i }).click();
    await page.waitForURL(/\/dashboard\/settings/, { timeout: 30_000 });
  });

  test('a destination the operator switched off is not offered', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // The deployment mounts the meetings and the knowledge spaces, and the
    // operator switched both off: their routes refuse, so neither is a door.
    // The list read the deployment's ceilings for these two, and offered them.
    await authenticate({ language: 'fr' });
    await mockApi([
      ...ROUTES,
      {
        url: '**/api/v1/config',
        json: {
          ...appConfig,
          features: { ...appConfig.features, meetings_enabled: true },
          capabilities: {
            meetings: { enabled: false, family: 'media' },
            rag_spaces: { enabled: false, family: 'knowledge' },
            workboard: { enabled: true, family: 'work' },
          },
        },
      },
    ]);
    await page.setViewportSize(PHONE);
    await page.goto('/fr/dashboard/chat');

    const trigger = page.getByRole('button', { name: 'Menu' });
    await expect(trigger).toBeVisible({ timeout: 30_000 });
    await trigger.click();

    await expect(page.getByRole('menuitem', { name: /Workboard/i })).toBeVisible();
    await expect(page.getByRole('menuitem', { name: /Réunions/i })).toHaveCount(0);
    await expect(page.getByRole('menuitem', { name: /Connaissances/i })).toHaveCount(0);
    // With the spaces off, « Documenter » holds one door: it IS that door, the workboard.
    await expect(page.getByRole('menuitem')).toHaveText(
      DESTINATIONS_OFFERED.map(name => (name === 'Documenter' ? 'Workboard' : name))
    );
  });

  test('the desktop keeps its plain link, and no menu', async ({ page, authenticate, mockApi }) => {
    // A menu on desktop would duplicate the visible nav and steal the "go
    // home" gesture the logo has always been.
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.setViewportSize(DESKTOP);
    await page.goto('/fr/dashboard/chat');

    await expect(page.getByRole('navigation')).toBeVisible({ timeout: 30_000 });
    // Both forms exist in the DOM (Tailwind hides one with `display`), so the
    // assertion is on VISIBILITY, not on presence.
    await expect(page.getByRole('button', { name: 'Menu' })).toBeHidden();
    await expect(page.locator('header a').filter({ hasText: 'LIA' }).first()).toBeVisible();
  });

  test('exactly one logo affordance exists at any width', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // The two forms are mounted exclusively; both showing would put two
    // "LIA" controls side by side in a header that already clips below 380 px.
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.goto('/fr/dashboard');

    // Addressed explicitly rather than by their shared "LIA" text: both are
    // mounted at every width, so the assertion is which ONE is displayed.
    const menuButton = page.getByRole('button', { name: 'Menu' });
    const homeLink = page.locator('header a').filter({ hasText: 'LIA' }).first();

    // The row of destinations starts at the `dock` breakpoint (74rem, 1184 px,
    // owner 2026-11-26): on `lg` (1024) its last icons ran under the controls.
    for (const { width, height, expectMenu } of [
      { width: 320, height: 640, expectMenu: true },
      { ...PHONE, expectMenu: true },
      { width: 767, height: 900, expectMenu: true },
      { width: 1024, height: 900, expectMenu: true },
      { width: 1183, height: 900, expectMenu: true },
      { width: 1184, height: 900, expectMenu: false },
      { ...DESKTOP, expectMenu: false },
    ]) {
      await page.setViewportSize({ width, height });
      await expect(menuButton, `${width}px: menu button`).toBeVisible({ visible: expectMenu });
      await expect(homeLink, `${width}px: home link`).toBeVisible({ visible: !expectMenu });
    }
  });

  /**
   * Opening the menu must not take the sticky header with it.
   *
   * Radix's MODAL mode locks the page scroll by putting `overflow: hidden` on
   * both axes of `body` (`react-remove-scroll`, `data-scroll-locked`). That
   * turns `body` back into a scrollport and every `position: sticky`
   * descendant re-anchors to it: measured here, the header jumped from
   * `top: 0` to `top: -900` the instant the menu opened, so the user had to
   * scroll all the way back up before the logo would work again. The menus are
   * therefore non-modal (see `ui/dropdown-menu.tsx`), and this pins it —
   * nothing in a component test can see it, and the header LOOKS fine until
   * the page is scrolled.
   */
  test('the header survives opening the menu mid-page', async ({ page, authenticate, mockApi }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ROUTES);
    await page.setViewportSize(PHONE);
    await page.goto('/fr/dashboard/settings');

    const trigger = page.getByRole('button', { name: 'Menu' });
    await expect(trigger).toBeVisible({ timeout: 30_000 });

    // This journey needs a page far taller than the screen, and the settings landing is one
    // only with its rail unfolded: its groups are folded on arrival (2026-12-23), and folded
    // the page is about one screen tall (measured at 390 px) — nothing to scroll 400 px.
    await unfoldSettingsRail(page.getByRole('navigation', { name: 'Sections des réglages' }));

    // Retry the scroll on every poll tick: on Firefox the settings page can
    // still be laying out when the one-shot scrollTo lands, so the document is
    // not yet 900px tall and the call clamps to 0 (weekly a11y-matrix red,
    // 2026-08-03/10/17). Re-issuing the scroll until it takes keeps the
    // precondition honest without a blind sleep.
    await expect
      .poll(
        () =>
          page.evaluate(() => {
            window.scrollTo(0, 900);
            return Math.round(window.scrollY);
          }),
        { timeout: 15_000, message: 'the page must really be scrolled for this to prove anything' }
      )
      .toBeGreaterThan(400);
    const scrolled = await page.evaluate(() => Math.round(window.scrollY));

    await trigger.click();
    await expect(page.getByRole('menu')).toBeVisible();

    const headerTop = await page.evaluate(() =>
      Math.round(document.querySelector('header')!.getBoundingClientRect().top)
    );
    expect(
      headerTop,
      `header drifted to ${headerTop} while the menu was open (scrollY=${scrolled})`
    ).toBeLessThan(140);
    expect(headerTop).toBeGreaterThanOrEqual(0);

    // And the menu is still usable from there.
    await expect(page.getByRole('menuitem')).toHaveText(DESTINATIONS_OFFERED);
  });
});
