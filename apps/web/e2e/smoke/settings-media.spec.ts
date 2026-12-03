/**
 * The « Media » settings section (2026-11-26, lots M and O of 2026-11-28), against a mocked API.
 *
 * What a person must be able to rely on:
 *  - the section opens from its deep link, shows the country the language names,
 *    the views the tabs open on and the favourite channels by name;
 *  - each change sends only the field it makes, and the favourites as a whole list;
 *  - the airing alert turns on alone, and the person sets its lead, its hours (a window: the
 *    two sent together) and the reminder's lead, within the bounds the API publishes;
 *  - the preferred genres of each tab are kept and dropped by a press, the whole list sent;
 *  - under the operator's switch the choices stay readable, the controls closed, and nothing
 *    is asked of the section that could only be refused;
 *  - nothing overflows a phone, in light or in dark, and axe finds nothing.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';

import { test, expect, type MockRoute } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { platformRoutes } from '../fixtures/media-platforms';
import { preferences } from '../../src/components/media/__tests__/fixtures';

function config(open: boolean) {
  return {
    sse: { heartbeat_interval_seconds: 30 },
    rate_limits: { enabled: false, per_minute: 60, burst: 10 },
    i18n: { supported_languages: ['en', 'fr', 'de', 'es', 'it', 'zh'], default_language: 'en' },
    features: { media_enabled: true },
    capabilities: { media: { enabled: open, family: 'media' } },
    api_version: 'v1',
  };
}

const CHANNELS = {
  country: 'FR',
  zone: 'Europe/Paris',
  state: 'ready',
  channels: [
    { source_id: 'TF1.fr', name: 'TF1', logo_url: null, rank: 1 },
    { source_id: 'France2.fr', name: 'France 2', logo_url: null, rank: 2 },
    { source_id: 'Arte.fr', name: 'Arte', logo_url: null, rank: 7 },
    { source_id: 'M6.fr', name: 'M6', logo_url: null, rank: 6 },
  ],
  source: { name: 'xmltvfr.fr', url: 'https://xmltvfr.fr/' },
};

/** TMDB's genres, as the cinema names them in the reader's language. */
const GENRES = [
  { id: 28, name: 'Action' },
  { id: 35, name: 'Comedy' },
  { id: 18, name: 'Drama' },
];

/** What the section asked of the API, by path: a closed section asks for its record alone. */
function asked(page: Page): string[] {
  const paths: string[] = [];
  page.on('request', request => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith('/api/v1/media/')) paths.push(pathname);
  });
  return paths;
}

function mediaRoutes(open: boolean, saved: unknown[]): MockRoute[] {
  let held = preferences({
    country: 'FR',
    country_chosen: null as string | null,
    tv_view: 'prime',
    cinema_view: 'all',
    favorite_channels: ['TF1.fr', 'Arte.fr'],
    favorite_channels_max: 40,
    countries: [
      { code: 'FR', zone: 'Europe/Paris' },
      { code: 'GB', zone: 'Europe/London' },
      { code: 'DE', zone: 'Europe/Berlin' },
    ],
    reminder_lead_minutes: 5,
    reminder_lead_minutes_max: 120,
    airing_alerts: false,
    airing_alert_lead_hours: 12,
    airing_alert_lead_hours_min: 1,
    airing_alert_lead_hours_max: 48,
    airing_alert_start_hour: 8,
    airing_alert_end_hour: 22,
    favorite_tv_genres: ['movie'],
    favorite_cinema_genres: [] as number[],
    favorite_cinema_genres_max: 30,
  });
  return [
    { url: '**/api/v1/config', json: config(open) },
    {
      url: /\/api\/v1\/media\/preferences(\?.*)?$/,
      handler: async route => {
        const request = route.request();
        if (request.method() === 'PATCH') {
          const body = request.postDataJSON() as Record<string, unknown>;
          saved.push(body);
          held = {
            ...held,
            ...body,
            ...('country' in body ? { country_chosen: body.country as string | null } : {}),
          };
        }
        await route.fulfill({ contentType: 'application/json', body: JSON.stringify(held) });
      },
    },
    { url: /\/api\/v1\/media\/tv\/channels(\?.*)?$/, json: CHANNELS },
    { url: /\/api\/v1\/media\/cinema\/genres$/, json: GENRES },
    { url: /\/api\/v1\/media\/stream\/genres$/, json: { movie: GENRES, tv: GENRES } },
    ...platformRoutes(),
  ];
}

async function openSection(page: Page, width: number, height: number) {
  await page.setViewportSize({ width, height });
  await page.goto('/en/dashboard/settings?section=media');
  await expect(page.getByLabel('Country')).toBeVisible();
}

/**
 * WCAG A and AA, as the other settings journeys scan their section: the section's title
 * is the shared `SettingsSection` primitive's `h3`, the same in every section, which
 * the best-practice rule `heading-order` reads as a skipped level.
 */
async function expectNoAxeViolation(page: Page) {
  const scan = await new AxeBuilder({ page })
    .include('#settings-section-media')
    .withTags(['wcag2a', 'wcag2aa'])
    .analyze();
  expect(scan.violations).toEqual([]);
}

test.describe('the Media settings', () => {
  for (const width of [390, 1280]) {
    test(`groups the choices by family: what every tab reads, then each tab's own at ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      await authenticate();
      await mockApi(mediaRoutes(true, []));
      await openSection(page, width, 900);
      const section = page.locator('#settings-section-media');
      const family = (name: string) => section.getByRole('region', { name, exact: true });
      // The families, in the order the tabs stand, the transverse choices first.
      await expect(section.getByRole('heading', { level: 3 })).toHaveText([
        'General',
        'TV',
        'Cinema',
        'Stream',
      ]);
      // What every tab reads is apart: the country, and whose data the section shows.
      await expect(family('General').getByLabel('Country', { exact: true })).toBeVisible();
      await expect(family('General').getByText('Sources and credits')).toBeVisible();
      // A tab's choices stand under its own name, and nowhere else.
      await expect(family('TV').getByLabel('The TV guide opens on')).toBeVisible();
      await expect(
        family('TV').getByRole('group', { name: 'Preferred genres on TV' })
      ).toBeVisible();
      await expect(family('TV').getByText('Favourite channels')).toBeVisible();
      await expect(family('Cinema').getByLabel('The cinema opens on')).toBeVisible();
      await expect(
        family('Cinema').getByRole('group', { name: 'Preferred genres at the cinema' })
      ).toBeVisible();
      await expect(family('Cinema').getByLabel('The TV guide opens on')).toHaveCount(0);
      await expect(family('Stream').getByLabel('Opening selection')).toBeVisible();
      await expect(family('General').getByLabel('Opening selection')).toHaveCount(0);
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
      ).toBe(true);
      await expectNoAxeViolation(page);
      await keepShot(section, `settings-media-families-${width}.png`);
    });
  }

  test('changes one choice at a time, each sent alone', async ({ page, authenticate, mockApi }) => {
    const saved: unknown[] = [];
    await authenticate();
    await mockApi(mediaRoutes(true, saved));
    await openSection(page, 1280, 900);

    await expect(page.getByLabel('Country')).toHaveValue('language');
    await expect(page.getByRole('option', { name: 'Follow my language (France)' })).toBeAttached();
    await expect(page.getByText('TF1', { exact: true })).toBeVisible();
    await expect(
      page.getByRole('button', { name: 'Remove Arte from your favourite channels' })
    ).toBeVisible();
    // The data's credits close the section (owner, 2026-12-01): TMDB's own mark and notice,
    // which its terms ask an application to show in such a section, and JustWatch.
    const credits = page.getByRole('group', { name: 'Sources and credits' });
    await expect(
      credits.getByText(
        'This product uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.'
      )
    ).toBeVisible();
    await expect(credits.getByRole('link', { name: /TMDB, The Movie Database/ })).toHaveAttribute(
      'href',
      'https://www.themoviedb.org/'
    );
    const mark = credits.getByAltText('TMDB, The Movie Database');
    await expect(mark).toHaveJSProperty('complete', true);
    expect(await mark.evaluate(image => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(
      0
    );
    await expect(credits.getByRole('link', { name: /JustWatch/ })).toHaveAttribute(
      'href',
      'https://www.justwatch.com/'
    );
    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('settings-media-1280-light.png'),
      fullPage: true,
    });

    // The keyboard reaches and changes a choice.
    await page.getByLabel('The TV guide opens on').focus();
    await page.getByLabel('The TV guide opens on').selectOption('live');
    await expect.poll(() => saved).toEqual([{ tv_view: 'live' }]);

    await page.getByLabel('Country').selectOption('DE');
    await expect.poll(() => saved.at(-1)).toEqual({ country: 'DE' });

    await page.getByLabel('Add a channel').selectOption('M6.fr');
    await expect
      .poll(() => saved.at(-1))
      .toEqual({ favorite_channels: ['TF1.fr', 'Arte.fr', 'M6.fr'] });
    await expect(page.getByText('M6', { exact: true })).toBeVisible();

    await page.getByRole('button', { name: 'Remove TF1 from your favourite channels' }).click();
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_channels: ['Arte.fr', 'M6.fr'] });
  });

  test('turns the airing alert on, then sets its lead, its hours and the reminder', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const saved: unknown[] = [];
    await authenticate();
    await mockApi(mediaRoutes(true, saved));
    await openSection(page, 1280, 900);

    const alert = page.getByRole('switch', { name: 'Tell me when a film of my list airs on TV' });
    await expect(alert).not.toBeChecked();
    await expect(alert).toHaveAccessibleDescription(
      'A notification up to 12 hours before it starts, between 8:00 AM and 10:00 PM on your clock.'
    );
    // The keyboard reaches and turns it on.
    await alert.focus();
    await page.keyboard.press('Space');
    await expect.poll(() => saved).toEqual([{ airing_alerts: true }]);
    await expect(alert).toBeChecked();
    await expect(alert).toBeFocused();

    // How far ahead: only the leads inside the bounds the API publishes are offered.
    const lead = page.getByLabel('Tell me', { exact: true });
    await expect(lead).toHaveValue('12');
    await expect(lead.getByRole('option')).toHaveText([
      '1 hour before it starts',
      '2 hours before it starts',
      '3 hours before it starts',
      '6 hours before it starts',
      '12 hours before it starts',
      '24 hours before it starts',
      '48 hours before it starts',
    ]);
    await lead.selectOption('3');
    await expect.poll(() => saved.at(-1)).toEqual({ airing_alert_lead_hours: 3 });

    // The hours are a window: the one left alone leaves with the one changed, and the
    // two never meet (a window with no hour in it tells nothing).
    const from = page.getByLabel('From', { exact: true });
    await expect(from.getByRole('option', { name: '10:00 PM' })).toBeDisabled();
    await from.selectOption('10');
    await expect
      .poll(() => saved.at(-1))
      .toEqual({ airing_alert_start_hour: 10, airing_alert_end_hour: 22 });
    await expect(alert).toHaveAccessibleDescription(
      'A notification up to 3 hours before it starts, between 10:00 AM and 10:00 PM on your clock.'
    );

    // « As it starts » is a lead of its own, sent as zero.
    await page.getByLabel('« Remind me » rings').selectOption({ label: 'As it starts' });
    await expect.poll(() => saved.at(-1)).toEqual({ reminder_lead_minutes: 0 });
    await expectNoAxeViolation(page);
    await page.locator('#settings-section-media').screenshot({
      path: test.info().outputPath('settings-media-airing-alert-1280-light.png'),
    });
  });

  test('keeps and drops a preferred genre by a press, the whole list sent', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const saved: unknown[] = [];
    await authenticate();
    await mockApi(mediaRoutes(true, saved));
    await openSection(page, 1280, 900);

    const tv = page.getByRole('group', { name: 'On TV' });
    await expect(tv.getByRole('button', { name: 'Film', exact: true })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    // No chip invites adult content.
    await expect(tv.getByRole('button', { name: 'Adult' })).toHaveCount(0);
    const documentary = tv.getByRole('button', { name: 'Documentary' });
    await documentary.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_tv_genres: ['movie', 'documentary'] });
    // The chip pressed keeps the keyboard: saving a choice never takes it.
    await expect(documentary).toBeFocused();
    await expect(documentary).toHaveAttribute('aria-pressed', 'true');

    // The cinema's genres are TMDB's, named in the reader's language, kept by their id.
    const cinema = page.getByRole('group', { name: 'At the cinema' });
    await cinema.getByRole('button', { name: 'Drama' }).click();
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_cinema_genres: [18] });
    await cinema.getByRole('button', { name: 'Drama' }).click();
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_cinema_genres: [] });
    await expectNoAxeViolation(page);
  });

  test('keeps Stream choices and separates film and series genres across a reload', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const saved: unknown[] = [];
    await authenticate();
    await mockApi(mediaRoutes(true, saved));
    await openSection(page, 390, 844);
    await page.getByLabel('Opening selection').selectOption('best_rated');
    await expect.poll(() => saved.at(-1)).toEqual({ stream_view: 'best_rated' });
    await page.getByLabel('Format', { exact: true }).selectOption('tv');
    await expect.poll(() => saved.at(-1)).toEqual({ stream_kind: 'tv' });
    const netflix = page
      .getByRole('group', { name: 'Favourite platforms' })
      .getByRole('button', { name: 'Netflix', exact: true });
    await netflix.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_stream_platforms: ['netflix'] });
    await expect(netflix).toBeFocused();
    const filmDrama = page
      .getByRole('group', { name: 'Films', exact: true })
      .getByRole('button', { name: 'Drama', exact: true });
    const seriesDrama = page
      .getByRole('group', { name: 'Series and programmes', exact: true })
      .getByRole('button', { name: 'Drama', exact: true });
    await filmDrama.click();
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_stream_movie_genres: [18] });
    await seriesDrama.click();
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_stream_tv_genres: [18] });
    await filmDrama.click();
    await expect.poll(() => saved.at(-1)).toEqual({ favorite_stream_movie_genres: [] });
    await page.reload();
    await expect(page.getByLabel('Opening selection')).toHaveValue('best_rated');
    await expect(page.getByLabel('Format', { exact: true })).toHaveValue('tv');
    await expect(netflix).toHaveAttribute('aria-pressed', 'true');
    await expect(filmDrama).toHaveAttribute('aria-pressed', 'false');
    await expect(seriesDrama).toHaveAttribute('aria-pressed', 'true');
    await expectNoAxeViolation(page);
  });

  test('keeps the choices readable under the operator’s switch, and asks nothing it would be refused', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const paths = asked(page);
    await authenticate();
    await mockApi(mediaRoutes(false, []));
    await openSection(page, 1280, 900);
    await expect(
      page.getByText(/The Media section is switched off on this instance/)
    ).toBeVisible();
    await expect(page.getByLabel('Country')).toBeDisabled();
    await expect(page.getByLabel('The cinema opens on')).toBeDisabled();
    await expect(
      page.getByRole('switch', { name: 'Tell me when a film of my list airs on TV' })
    ).toBeDisabled();
    await expect(page.getByLabel('Tell me', { exact: true })).toBeDisabled();
    await expect(page.getByLabel('« Remind me » rings')).toBeDisabled();
    await expect(
      page.getByRole('group', { name: 'On TV' }).getByRole('button', { name: 'Film', exact: true })
    ).toBeDisabled();
    // The section's own reads close with the switch: a favourite keeps its id, the cinema's
    // genres are counted, and no failed read with a Retry that could never work is drawn.
    await expect(page.getByText('TF1.fr', { exact: true })).toBeVisible();
    await expect(
      page.getByRole('group', { name: 'At the cinema' }).getByText('0 genres kept.')
    ).toBeVisible();
    await expect(page.getByLabel('Opening selection')).toBeDisabled();
    const platforms = page.getByRole('group', { name: 'Favourite platforms' }).getByRole('button');
    await expect(platforms.first()).toBeDisabled();
    for (const platform of await platforms.all()) await expect(platform).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Try again' })).toHaveCount(0);
    expect(new Set(paths)).toEqual(new Set(['/api/v1/media/preferences']));
    await page.screenshot({ path: test.info().outputPath('settings-media-switched-off.png') });
  });

  test('reads on a phone, in dark, without overflowing', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ theme: 'dark' });
    await mockApi(mediaRoutes(true, []));
    await openSection(page, 390, 844);
    // The hours of the alert share a row; every chip of a genre wraps inside the section.
    const from = await page.getByLabel('From', { exact: true }).boundingBox();
    const until = await page.getByLabel('Until', { exact: true }).boundingBox();
    expect(from && until && Math.abs(from.y - until.y) < 1).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true
    );
    await expectNoAxeViolation(page);
    await page.screenshot({
      path: test.info().outputPath('settings-media-390-dark.png'),
      fullPage: true,
    });

    // The narrowest phone: nothing overflows there either.
    await page.setViewportSize({ width: 320, height: 700 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
      true
    );
  });
});
