/**
 * The accounts a model lives in, as an administrator hands them over, follows them and holds
 * them (spec 2026-12-22). Hermetic: /auth/me returns a superuser, the server is the small one of
 * `../fixtures/residents`, every other API call dies on the catch-all.
 *
 * What only a browser proves, with the real sentences:
 *  - the switch of the users' table always asks first, says what it means, takes a dismissal for
 *    a refusal, and gives the keyboard back to the switch;
 *  - a phone reads every state of an account with no horizontal scroll, and its acts, folded
 *    behind the « ⋮ », give the keyboard back to it;
 *  - the journal of an account states its exact total and turns its pages;
 *  - no language squeezes a word out of its box at the narrowest width.
 */
import type { Locator, Page } from '@playwright/test';

import { makeUsageLimitsUser } from '../../src/__tests__/factories';
import { scanPage } from '../a11y/scan';
import { test, expect, type MockRoute } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import {
  READING_LANGUAGES,
  residentServer,
  residentsOfEveryState,
  routeLanguage,
  wordsOf,
} from '../fixtures/residents';
import { squeezedBoxes } from '../fixtures/squeezed-boxes';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

const PHONE = { width: 390, height: 844 };
const NARROW = { width: 320, height: 720 };
const DESK = { width: 1440, height: 900 };

const fr = wordsOf('fr');
const KEYS = 'settings.admin.residents';

/** One section of the settings, laid out with its fonts. */
async function openSection(page: Page, section: string, language = 'fr'): Promise<Locator> {
  await page.goto(`/${routeLanguage(language)}/dashboard/settings?section=${section}`);
  const root = page.locator(`#settings-section-${section}`);
  await expect(root).toBeVisible({ timeout: 30_000 });
  await awaitStyledPage(page, section);
  return root;
}

const cardOf = (section: Locator, email: string) =>
  section.getByRole('listitem').filter({ hasText: email }).first();

test.describe('handing an account over from the users table', () => {
  const FANNY = 'fanny@example.org';
  const switchOf = (page: Page, email: string) =>
    page.getByRole('switch', { name: fr(`${KEYS}.switch.label`, { email }) });
  const rowOf = (page: Page, email: string) => page.getByRole('row').filter({ hasText: email });

  test('each way is asked first, and the keyboard comes back to the switch', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize(DESK);
    await authenticate({ language: 'fr', is_superuser: true });
    const server = residentServer(residentsOfEveryState().slice(0, 1));
    await mockApi(server.routes);
    await openSection(page, 'admin-users');

    // Who is lived in already is said on the row; an administrator's account has no switch.
    await expect(switchOf(page, 'ada@example.org')).toBeChecked();
    await expect(rowOf(page, 'ada@example.org')).toContainText(fr(`${KEYS}.switch.badge`));
    await expect(switchOf(page, 'root@example.org')).toHaveCount(0);
    await expect(rowOf(page, 'root@example.org')).toContainText(fr(`${KEYS}.switch.not_offered`));

    const toggle = switchOf(page, FANNY);
    await expect(toggle).not.toBeChecked();
    await toggle.focus();
    await page.keyboard.press('Space');

    const question = page.getByRole('alertdialog', {
      name: fr(`${KEYS}.switch.on_title`, { email: FANNY }),
    });
    await expect(question).toContainText(fr(`${KEYS}.switch.on_meaning`));
    await expect(question).toContainText(fr(`${KEYS}.switch.on_used`));
    await expect(question).toContainText(fr(`${KEYS}.switch.on_first`));
    await keepShot(page, 'switch-question-desk.png');

    // Dismissed, it is refused: nothing left, and the keyboard is where it was.
    await page.keyboard.press('Escape');
    await expect(question).toBeHidden();
    await expect(toggle).toBeFocused();
    await expect(toggle).not.toBeChecked();
    expect(server.sent).toEqual([]);

    await page.keyboard.press('Space');
    await question.getByRole('button', { name: fr(`${KEYS}.switch.on_confirm`) }).click();
    await expect(toggle).toBeChecked();
    await expect(toggle).toBeFocused();
    await expect(rowOf(page, FANNY)).toContainText(fr(`${KEYS}.switch.badge`));
    await expect(page.getByText(fr(`${KEYS}.switch.on_done`, { email: FANNY }))).toBeVisible();
    await keepShot(page, 'users-table-desk.png');

    await page.keyboard.press('Space');
    const back = page.getByRole('alertdialog', {
      name: fr(`${KEYS}.switch.off_title`, { email: FANNY }),
    });
    await expect(back).toContainText(fr(`${KEYS}.switch.off_meaning`));
    await back.getByRole('button', { name: fr(`${KEYS}.switch.off_confirm`) }).click();
    await expect(toggle).not.toBeChecked();
    await expect(toggle).toBeFocused();
    await expect(rowOf(page, FANNY)).not.toContainText(fr(`${KEYS}.switch.badge`));

    expect(server.sent.map(({ act, body }) => ({ act, body }))).toEqual([
      { act: 'switch', body: { enabled: true } },
      { act: 'switch', body: { enabled: false } },
    ]);
  });

  test('its question fits the narrowest phone, in the longest language', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const de = wordsOf('de');
    await page.setViewportSize(NARROW);
    await prepareTheme(page, 'dark');
    await authenticate({ language: 'de', is_superuser: true, theme: 'dark' });
    await mockApi(residentServer([]).routes);
    await openSection(page, 'admin-users', 'de');

    await page
      .getByRole('switch', { name: de(`${KEYS}.switch.label`, { email: 'ada@example.org' }) })
      .click();
    const question = page.getByRole('alertdialog');
    await expect(question).toContainText(de(`${KEYS}.switch.on_meaning`));
    await expect(question).toContainText(de(`${KEYS}.switch.on_used`));
    expect(await squeezedBoxes(question)).toEqual([]);
    // Both answers are in reach, the refusing one included.
    for (const answer of [de('common.cancel'), de(`${KEYS}.switch.on_confirm`)]) {
      const button = question.getByRole('button', { name: answer });
      await button.scrollIntoViewIfNeeded();
      await expect(button).toBeInViewport({ ratio: 1 });
    }
    await keepShot(page, 'switch-question-de-320.png');
    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      'resident-switch-question',
      '[role="alertdialog"]'
    );
    expect(blocking, summary).toEqual([]);
  });
});

test.describe('following them', () => {
  test('a phone reads every state, holds an account and gives the keyboard back', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize(PHONE);
    await authenticate({ language: 'fr', is_superuser: true });
    const server = residentServer(residentsOfEveryState());
    await mockApi(server.routes);
    const section = await openSection(page, 'admin-residents');

    await expect(section.getByText(fr(`${KEYS}.count_other`, { count: 5 }))).toBeVisible();
    for (const [email, state] of [
      ['ada@example.org', 'asleep'],
      ['bruno@example.org', 'in_session'],
      ['chloe.schwarzenberger-oberhauser@verwaltung.example.org', 'paused'],
      ['dario@example.org', 'blocked'],
      ['elsa@example.org', 'off'],
    ] as const) {
      await expect(cardOf(section, email)).toContainText(fr(`${KEYS}.state.${state}`));
    }
    await expectNoOverflow(page, 'residents, phone');
    expect(await squeezedBoxes(section)).toEqual([]);
    await keepShot(page, 'residents-fr-390.png', { fullPage: true });
    const { blocking, summary } = await scanPage(
      page,
      testInfo,
      'admin-residents',
      '#settings-section-admin-residents'
    );
    expect(blocking, summary).toEqual([]);

    const card = cardOf(section, 'ada@example.org');
    const menu = card.getByRole('button', { name: fr(`${KEYS}.actions.menu`, { name: 'Ada' }) });
    const choose = async (act: string) => {
      await menu.focus();
      await page.keyboard.press('Enter');
      await page.getByRole('menuitem', { name: fr(`${KEYS}.actions.${act}`), exact: true }).click();
    };

    // A pause asks for its reason, and says who will read it.
    await choose('pause');
    const question = page.getByRole('dialog', { name: fr(`${KEYS}.pause.title`, { name: 'Ada' }) });
    await expect(question).toContainText(fr(`${KEYS}.pause.meaning`));
    await expect(question).toContainText(fr(`${KEYS}.pause.note_hint`));
    await question.getByRole('textbox', { name: fr(`${KEYS}.pause.note`) }).fill('Trop bavarde.');
    await keepShot(page, 'pause-question-fr-390.png');
    await question.getByRole('button', { name: fr(`${KEYS}.pause.confirm`) }).click();
    await expect(question).toBeHidden();
    await expect(card).toContainText(fr(`${KEYS}.state.paused`));
    await expect(card).toContainText('Trop bavarde.');
    await expect(menu).toBeFocused();

    await choose('resume');
    await expect(card).toContainText(fr(`${KEYS}.state.asleep`));
    await expect(card).not.toContainText('Trop bavarde.');
    await expect(menu).toBeFocused();

    await choose('wake');
    await expect(card).toContainText(fr(`${KEYS}.next.due`));
    await expect(card).toContainText(fr(`${KEYS}.trigger.manual`));
    await expect(menu).toBeFocused();

    expect(server.sent.map(({ act, body }) => ({ act, body }))).toEqual([
      { act: 'pause', body: { note: 'Trop bavarde.' } },
      { act: 'resume', body: null },
      { act: 'wake', body: null },
    ]);
  });

  test('the journal of an account states its exact total and turns its pages', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize(DESK);
    await authenticate({ language: 'fr', is_superuser: true });
    await mockApi(residentServer(residentsOfEveryState()).routes);
    const section = await openSection(page, 'admin-residents');
    const card = cardOf(section, 'ada@example.org');

    await card.locator('summary').click();
    const sessions = card.getByRole('list', { name: fr(`${KEYS}.journal.title`) });
    await expect(card.getByText(fr(`${KEYS}.journal.total_other`, { count: 12 }))).toBeVisible();
    await expect(sessions.getByRole('listitem')).toHaveCount(10);
    await expect(sessions.getByRole('listitem').first()).toContainText(
      fr(`${KEYS}.journal.steps_other`, { count: 12 })
    );
    await keepShot(page, 'residents-journal-desk.png', { fullPage: true });

    const next = card.getByRole('button', { name: fr('common.next') });
    await next.click();
    await expect(sessions.getByRole('listitem')).toHaveCount(2);
    // The last session of all: one answer of its model, in the singular.
    await expect(sessions.getByRole('listitem').last()).toContainText(
      fr(`${KEYS}.journal.steps_one`, { count: 1 })
    );
    await expect(next).toBeFocused();
  });

  test('switched off for the instance, the section says so and wakes nobody', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize(PHONE);
    await authenticate({ language: 'fr', is_superuser: true });
    await mockApi(residentServer(residentsOfEveryState(), false).routes);
    const section = await openSection(page, 'admin-residents');

    await expect(section.getByText(fr(`${KEYS}.closed`))).toBeVisible();
    const card = cardOf(section, 'ada@example.org');
    await expect(card).toContainText(fr(`${KEYS}.next.none`));
    await card.getByRole('button', { name: fr(`${KEYS}.actions.menu`, { name: 'Ada' }) }).click();
    await expect(page.getByRole('menuitem', { name: fr(`${KEYS}.actions.pause`) })).toBeVisible();
    await expect(page.getByRole('menuitem', { name: fr(`${KEYS}.actions.wake`) })).toHaveCount(0);
  });

  for (const language of READING_LANGUAGES) {
    test(`nothing is squeezed on the narrowest phone (${language})`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      const say = wordsOf(language);
      await page.setViewportSize(NARROW);
      await prepareTheme(page, 'dark');
      await authenticate({ language, is_superuser: true, theme: 'dark', font_size: 20 });
      await mockApi(residentServer(residentsOfEveryState()).routes);
      const section = await openSection(page, 'admin-residents', language);

      const card = cardOf(section, 'dario@example.org');
      await card.locator('summary').click();
      await expect(card.getByText(say(`${KEYS}.journal.total_other`, { count: 12 }))).toBeVisible();
      expect(await squeezedBoxes(section)).toEqual([]);
      await expectNoOverflow(page, `residents, 320 px, ${language}`);
      await keepShot(page, `residents-${language}-320.png`, { fullPage: true });

      const name = 'Chloé Schwarzenberger-Oberhauser';
      await cardOf(section, 'chloe.schwarzenberger')
        .getByRole('button', { name: say(`${KEYS}.actions.menu`, { name }) })
        .click();
      expect(await squeezedBoxes(page.getByRole('menu'))).toEqual([]);
      await page.keyboard.press('Escape');

      await card
        .getByRole('button', { name: say(`${KEYS}.actions.menu`, { name: 'Dario' }) })
        .click();
      await page.getByRole('menuitem', { name: say(`${KEYS}.actions.pause`) }).click();
      const question = page.getByRole('dialog');
      await expect(question).toContainText(say(`${KEYS}.pause.meaning`));
      expect(await squeezedBoxes(question)).toEqual([]);
      await keepShot(page, `pause-question-${language}-320.png`);
    });
  }
});

test.describe('elsewhere the model of an account is said', () => {
  const OWN_MODEL = 'usage_limits.table.own_model';

  test('the usage limits tell what its own model took of the period', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize(DESK);
    await authenticate({ language: 'fr', is_superuser: true });
    const person = makeUsageLimitsUser({ user_id: 'person', email: 'fanny@example.org' });
    const lived = makeUsageLimitsUser({
      user_id: 'lived',
      email: 'ada@example.org',
      cycle_tokens: 912_000,
      token_limit_per_cycle: 2_000_000,
      cycle_cost: 1.2,
      own_model_cycle_tokens: 640_000,
      own_model_cycle_cost: '0.801200',
    });
    const limits: MockRoute[] = [
      {
        url: '**/api/v1/usage-limits/admin/instance-daily-budget',
        json: {
          ceiling_eur: '20.00',
          deployment_ceiling_eur: '25.00',
          effective_ceiling_eur: '20.00',
          spent_today_eur: '5.64',
          runs_today: 84,
          is_default: false,
        },
      },
      {
        url: '**/api/v1/usage-limits/admin/users*',
        json: { users: [lived, person], total: 2, page: 1, page_size: 20, total_pages: 1 },
      },
    ];
    await mockApi([...residentServer([]).routes, ...limits]);
    const section = await openSection(page, 'admin-usage-limits');

    const rowOf = (email: string) => section.getByRole('row').filter({ hasText: email });
    const row = rowOf('ada@example.org');
    await expect(row).toContainText(fr(OWN_MODEL, { share: '0,80 €' }));
    // An account nobody but its person uses has nothing to tell apart.
    const before = fr(OWN_MODEL, { share: '' }).split(':')[0].trim();
    await expect(rowOf('ada@example.org').getByText(before)).toHaveCount(2);
    await expect(rowOf('fanny@example.org').getByText(before)).toHaveCount(0);
    await keepShot(page, 'usage-limits-desk.png');
  });

  for (const language of READING_LANGUAGES) {
    test(`a peer whose account an AI runs is said so on a phone (${language})`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      const say = wordsOf(language);
      const peer = {
        id: '00000000-0000-4000-8000-000000000102',
        peer_id: '00000000-0000-4000-8000-000000000202',
        peer_display_name: 'Chloé Schwarzenberger-Oberhauser',
        peer_email_hint: 'c•••@example.test',
        peer_email: null,
        status: 'accepted',
        direction: null,
        requested_at: '2026-10-12T08:00:00Z',
        responded_at: '2026-10-12T09:00:00Z',
        context_message: null,
        my_shares: [],
        their_shares: [],
        lived_in_by_a_model: true,
      };
      const [config, ...rest] = residentServer([]).routes;
      const mounted = config.json as { features: Record<string, unknown> };
      await page.setViewportSize(NARROW);
      await authenticate({ language, font_size: 20 });
      await mockApi([
        ...rest,
        {
          url: '**/api/v1/config',
          json: { ...mounted, features: { ...mounted.features, peers_enabled: true } },
        },
        { url: '**/api/v1/peers/me', json: { discovery_enabled: true, email_visible: false } },
        {
          url: '**/api/v1/peers/requests',
          json: [
            {
              ...peer,
              id: '00000000-0000-4000-8000-000000000103',
              status: 'pending',
              direction: 'incoming',
              responded_at: null,
            },
          ],
        },
        { url: '**/api/v1/peers/connections', json: [peer] },
        { url: '**/api/v1/peers/blocks', json: [] },
        { url: '**/api/v1/peers/access-log', json: [] },
      ]);
      const section = await openSection(page, 'peer-connections', language);

      // A request waits behind its fold; a connection stands in the list.
      await section
        .locator('summary')
        .filter({ hasText: say('settings.peers.requests.title') })
        .click();
      const said = section.getByText(say('settings.peers.lived_in_by_a_model'));
      await expect(said).toHaveCount(2);
      for (const row of await section.getByRole('listitem').filter({ has: said }).all()) {
        expect(await squeezedBoxes(row)).toEqual([]);
      }
      await expectNoOverflow(page, `peers, 320 px, ${language}`);
      await said.last().scrollIntoViewIfNeeded();
      await keepShot(page, `peers-${language}-320.png`, { fullPage: true });
    });
  }
});
