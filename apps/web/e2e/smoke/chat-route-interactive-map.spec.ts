/**
 * Actual SDK seam and production CSP, with local synthetic SDK/API only.
 *
 * The map comes by itself once its card is looked at (ADR-352 amendment
 * 2026-11-23): nobody clicks for it, the offer returns only where its own load
 * was refused, and a card nobody scrolled to is never asked for.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, waitForHydration } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import { lookAt } from '../fixtures/reader-scroll';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';

const geometry = {
  version: 1,
  primary_id: 'route-1',
  omitted_count: 0,
  routes: [
    { id: 'route-0', polyline: '??_ibE_ibE', distance_meters: 0, duration_seconds: 0 },
    { id: 'route-1', polyline: '??_seK_seK', distance_meters: 1200, duration_seconds: 180 },
  ],
};
const content = `<div class="lia-card lia-route"><div class="lia-route-map" data-route-map="${JSON.stringify(geometry).replaceAll('"', '&quot;')}"><a href="https://www.google.com/maps">SOURCE_MAP</a></div></div>`;
const sdk = `(() => {
  const current=document.currentScript;
  const callback=new URL(current.src).searchParams.get('callback').split('.')[1];
  window.__mapWitness={maps:0,paths:[],styles:[],clicked:null};
  class Map { constructor(element){const box=element.getBoundingClientRect();if(box.width<50||box.height<100)throw Error('collapsed map');window.__mapWitness.maps++;element.innerHTML='<div style="height:100%;background:linear-gradient(160deg,#d8e9dd,#c6d8f0);display:grid;place-items:center;color:#111">LOCAL_SDK_MAP</div>';} fitBounds(){} setOptions(){} }
  class Polyline { constructor(options){this.options=options;window.__mapWitness.paths.push(options.path);} setMap(){} setOptions(options){window.__mapWitness.styles.push(options);} addListener(event,callback){if(!window.__mapWitness.clicked)window.__mapWitness.clicked=callback;return {remove(){}};} }
  class Bounds {extend(){} }
  window.google={maps:{MapTypeControlStyle:{DROPDOWN_MENU:1},Map,Polyline,LatLngBounds:Bounds,event:{clearInstanceListeners(){}}}};
  window.liaRouteMapsCallbacks[callback]();
})()`;

for (const sample of [
  { width: 1280, theme: 'light', retry: false },
  { width: 1280, theme: 'dark', retry: false },
  { width: 390, theme: 'light', retry: false },
  { width: 390, theme: 'dark', retry: false },
  { width: 320, theme: 'oled', retry: false },
  { width: 320, theme: 'dark', retry: true },
]) {
  test(`exact interactive routes ${sample.width} ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 1000 });
    await authenticate({ language: 'fr', response_display_mode: 'cards' });
    let scripts = 0,
      admissions = 0,
      reports = 0;
    await mockApi([
      ...loadedChatRoutes(),
      {
        url: '**/api/v1/config',
        json: {
          sse: { heartbeat_interval_seconds: 30 },
          rate_limits: { enabled: false, per_minute: 60, burst: 10 },
          i18n: { supported_languages: ['fr'], default_language: 'fr' },
          features: { interactive_route_maps_enabled: true },
          route_maps: { enabled: true, estimated_cost_eur: '0.006' },
          api_version: '1',
        },
      },
      {
        url: '**/api/v1/conversations/me/messages*',
        json: {
          messages: [
            {
              id: '00000000-0000-4000-8000-00000000c499',
              role: 'assistant',
              content,
              created_at: '2026-10-03T09:00:00Z',
              metadata: null,
            },
          ],
          conversation_id: '00000000-0000-4000-8000-00000000c099',
          total_count: 1,
          has_more: false,
          next_cursor: null,
        },
      },
      {
        url: '**/api/v1/connectors/google-maps/load-admissions',
        handler: async route => {
          admissions++;
          await route.fulfill({
            json: { api_key: 'hermetic-public-key', load_token: 'same-account-grant' },
          });
        },
      },
      {
        url: '**/api/v1/connectors/google-maps/load-reports',
        handler: async route => {
          reports++;
          expect(route.request().postDataJSON()).toEqual({ load_token: 'same-account-grant' });
          await route.fulfill({ json: { recorded: true } });
        },
      },
    ]);
    await page.route('https://maps.googleapis.com/**', async route => {
      scripts++;
      // The map's own load fails, then the first load the person asks for.
      if (sample.retry && scripts <= 2) {
        await route.abort('failed');
        return;
      }
      await route.fulfill({
        contentType: 'application/javascript',
        headers: {
          'access-control-allow-origin': '*',
          'cross-origin-resource-policy': 'cross-origin',
        },
        body: sdk,
      });
    });
    await page.goto('/fr/dashboard/chat');
    await waitForHydration(page);
    await awaitStyledPage(page, 'interactive routes');
    await page.evaluate(theme => {
      document.documentElement.classList.toggle('dark', theme !== 'light');
      document.documentElement.toggleAttribute('data-oled', theme === 'oled');
    }, sample.theme);
    const card = page.locator('.lia-card.lia-route');
    const activate = card.getByRole('button', { name: 'Explorer la carte' });
    const stage = card.locator('.lia-route-map__stage');
    const source = card.getByRole('link', { name: 'SOURCE_MAP' });
    await expect(card).toContainText('0,006');
    // Looking at the map is what asks for it: nobody clicks.
    await lookAt(page, card.locator('.lia-route-map__content'));
    if (sample.retry) {
      // Its own load refused: nothing is said, the source stays, the person is asked.
      await expect(activate).toBeVisible();
      await expect(card.getByRole('alert')).toHaveCount(0);
      await expect(source).toBeVisible();
      const sourceBox = await source.boundingBox();
      const refusedBox = await stage.boundingBox();
      if (!sourceBox || !refusedBox) throw new Error('Missing refused-map geometry');
      expect(refusedBox.height).toBeLessThanOrEqual(sourceBox.height + 8);
      expect(reports).toBe(0);
      await activate.focus();
      await activate.press('Enter');
      await expect(card.getByRole('alert')).toContainText('La carte est indisponible');
      await expect(activate).toBeFocused();
      await expect(source).toBeVisible();
      const errorBox = await stage.boundingBox();
      if (!errorBox) throw new Error('Missing failed-map geometry');
      expect(errorBox.height).toBeLessThanOrEqual(sourceBox.height + 8);
      expect(reports).toBe(0);
      await activate.press('Enter');
    }
    await expect(
      card.getByRole('region', { name: 'Carte interactive des itinéraires' })
    ).toBeVisible();
    await expect(card).toContainText('LOCAL_SDK_MAP');
    // Come by itself, the map leaves nothing to click for; asked for, its control keeps the focus.
    if (sample.retry) await expect(activate).toBeFocused();
    else await expect(activate).toHaveCount(0);
    await expect(card).toContainText('0,006');
    const alt = card.getByRole('button', { name: 'Alternative 1 0 km · 0 min' });
    await alt.focus();
    await alt.press('Enter');
    await expect(alt).toHaveAttribute('aria-pressed', 'true');
    await expect(card.getByRole('status')).toHaveText('Alternative 1 · 0 km · 0 min');
    await card.getByRole('button', { name: 'Recentrer sur la sélection' }).click();
    await expect.poll(() => reports).toBe(1);
    expect(admissions).toBe(sample.retry ? 3 : 1);
    expect(scripts).toBe(sample.retry ? 3 : 1);
    const witness = await page.evaluate(() => Reflect.get(window, '__mapWitness'));
    expect(witness.maps).toBe(1);
    expect(witness.paths).toEqual([
      [
        { lat: 0, lng: 0 },
        { lat: 1, lng: 1 },
      ],
      [
        { lat: 0, lng: 0 },
        { lat: 2, lng: 2 },
      ],
    ]);
    for (const button of await card.getByRole('button').all())
      expect((await button.boundingBox())?.height).toBeGreaterThanOrEqual(44);
    await expectNoOverflow(page, 'interactive map');
    expect(
      (
        await new AxeBuilder({ page })
          .include('.lia-card.lia-route')
          .withTags(['wcag2a', 'wcag2aa', 'wcag21aa'])
          .analyze()
      ).violations
    ).toEqual([]);
    await card.screenshot({
      path: test.info().outputPath(`interactive-${sample.theme}.png`),
      style: 'nextjs-portal {display:none!important}',
    });
  });
}

const routeConfig = {
  sse: { heartbeat_interval_seconds: 30 },
  rate_limits: { enabled: false, per_minute: 60, burst: 10 },
  i18n: { supported_languages: ['fr'], default_language: 'fr' },
  features: { interactive_route_maps_enabled: true },
  route_maps: { enabled: true, estimated_cost_eur: '0.006' },
  api_version: '1',
};

/** The API serves a thread newest first. */
function thread(...contents: string[]) {
  return {
    messages: contents.map((answer, index) => ({
      id: `00000000-0000-4000-8000-00000000c4${String(90 + index)}`,
      role: 'assistant',
      content: answer,
      created_at: new Date(Date.UTC(2026, 9, 3, 9, contents.length - index)).toISOString(),
      metadata: null,
    })),
    conversation_id: '00000000-0000-4000-8000-00000000c099',
    total_count: contents.length,
    has_more: false,
    next_cursor: null,
  };
}

test('a route map nobody looks at is never asked for, and comes once scrolled to', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await authenticate({ language: 'fr', response_display_mode: 'cards' });
  let scripts = 0,
    admissions = 0;
  const later = Array.from(
    { length: 60 },
    (_, index) => `Paragraphe ${index + 1} de la réponse suivante.`
  ).join('\n\n');
  await mockApi([
    ...loadedChatRoutes(),
    { url: '**/api/v1/config', json: routeConfig },
    // The long answer is the latest: the card stands above it, off screen.
    { url: '**/api/v1/conversations/me/messages*', json: thread(later, content) },
    {
      url: '**/api/v1/connectors/google-maps/load-admissions',
      handler: async route => {
        admissions++;
        await route.fulfill({
          json: { api_key: 'hermetic-public-key', load_token: 'same-account-grant' },
        });
      },
    },
    { url: '**/api/v1/connectors/google-maps/load-reports', json: { recorded: true } },
  ]);
  await page.route('https://maps.googleapis.com/**', async route => {
    scripts++;
    await route.fulfill({
      contentType: 'application/javascript',
      headers: {
        'access-control-allow-origin': '*',
        'cross-origin-resource-policy': 'cross-origin',
      },
      body: sdk,
    });
  });
  await page.goto('/fr/dashboard/chat');
  await waitForHydration(page);
  await awaitStyledPage(page, 'unseen interactive route');
  const card = page.locator('.lia-card.lia-route');
  const latest = page.getByText('Paragraphe 60 de la réponse suivante.');
  // The thread opens on its latest answer: the card is mounted, above the screen.
  await expect(latest).toBeInViewport();
  await expect(card).toBeAttached();
  await expect(card).not.toBeInViewport();
  // Several times the wait a card on screen is given: nothing is admitted, loaded or billed.
  await page.waitForTimeout(1500);
  expect(admissions).toBe(0);
  expect(scripts).toBe(0);
  await expect(card.getByRole('button', { name: 'Explorer la carte' })).toHaveCount(0);

  // The reader scrolls up to the card: its map comes, once.
  await latest.hover();
  await page.mouse.wheel(0, -20000);
  await expect(card).toBeInViewport();
  await expect(
    card.getByRole('region', { name: 'Carte interactive des itinéraires' })
  ).toBeVisible();
  await expect(card).toContainText('LOCAL_SDK_MAP');
  expect(admissions).toBe(1);
  expect(scripts).toBe(1);
  // Scrolled away and back, the map that is there costs nothing more.
  await page.mouse.wheel(0, 20000);
  await expect(card).not.toBeInViewport();
  await page.mouse.wheel(0, -20000);
  await expect(card).toBeInViewport();
  await expect(card).toContainText('LOCAL_SDK_MAP');
  await page.waitForTimeout(900);
  expect(admissions).toBe(1);
  expect(scripts).toBe(1);
});

test('a route map under a fold nobody opened is never asked for', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'fr', response_display_mode: 'cards' });
  let admissions = 0;
  const folded = `<details class="lia-card-collection" data-card-version="2"><summary>Voir le détail (1)</summary><div class="lia-card-collection__content">${content}</div></details>`;
  await mockApi([
    ...loadedChatRoutes(),
    { url: '**/api/v1/config', json: routeConfig },
    { url: '**/api/v1/conversations/me/messages*', json: thread(folded) },
    {
      url: '**/api/v1/connectors/google-maps/load-admissions',
      handler: async route => {
        admissions++;
        await route.fulfill({
          json: { api_key: 'hermetic-public-key', load_token: 'same-account-grant' },
        });
      },
    },
    { url: '**/api/v1/connectors/google-maps/load-reports', json: { recorded: true } },
  ]);
  await page.route('https://maps.googleapis.com/**', route =>
    route.fulfill({
      contentType: 'application/javascript',
      headers: {
        'access-control-allow-origin': '*',
        'cross-origin-resource-policy': 'cross-origin',
      },
      body: sdk,
    })
  );
  await page.goto('/fr/dashboard/chat');
  await waitForHydration(page);
  await awaitStyledPage(page, 'folded interactive route');
  const fold = page.locator('details.lia-card-collection');
  const summary = fold.locator('summary');
  await expect(summary).toBeInViewport();
  await page.waitForTimeout(1500);
  expect(admissions).toBe(0);

  await summary.click();
  const card = page.locator('.lia-card.lia-route');
  await expect(
    card.getByRole('region', { name: 'Carte interactive des itinéraires' })
  ).toBeVisible();
  expect(admissions).toBe(1);
  // Folded again with its map built, then reopened: the same map, no other admission.
  await summary.click();
  await expect(card).toBeHidden();
  await page.waitForTimeout(900);
  await summary.click();
  await expect(card).toContainText('LOCAL_SDK_MAP');
  await page.waitForTimeout(900);
  expect(admissions).toBe(1);
});
