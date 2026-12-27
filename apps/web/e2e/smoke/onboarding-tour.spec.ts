/**
 * The guided tour of a new account — played, not told.
 *
 * A newcomer's first screen is a dialogue of eight steps presented by their
 * companion: demonstrations written in advance, real settings through the
 * settings' own doors, and a last button that opens the chat on a sentence
 * ready to send. The unit tests hold each step; only a browser holds what a
 * step cannot see of itself:
 *
 * - the END: one record of completion, the tour gone for good, the sentence in
 *   the composer and nothing sent;
 * - what is KEPT: a colour chosen in the tour is still the application's after
 *   a reload, because it was written to the account;
 * - what is NOT asked of the server: a demonstration confirms a draft, takes a
 *   verdict, erases a memory, and no request leaves the browser for it;
 * - the PAGE: no step scrolls sideways on a phone, no box holds more than it
 *   shows, the way on stays in sight, in each of the six languages (a word is
 *   longer in German, and what fits in French proves nothing for it), and no
 *   scene is squeezed on a laptop.
 *
 * The suite runs with reduced motion: every scene is whole when its step opens.
 */
import type { Page, Request } from '@playwright/test';

import { scanPage } from '../a11y/scan';
import {
  chatRoutes,
  expect,
  makeTestUser,
  test,
  type ChatBody,
  type MockRoute,
  type TestUser,
} from '../fixtures';
import { appConfig } from '../fixtures/app-config';

const CAPABILITY_FAMILIES = {
  memory: 'knowledge',
  interests: 'knowledge',
  heartbeat: 'work',
  workbench: 'work',
} as const;

type Capability = keyof typeof CAPABILITY_FAMILIES;

/** `/config` of an instance that offers what the tour can show, less what a journey switches off. */
function instance(off: readonly Capability[] = []): MockRoute {
  const capabilities = Object.fromEntries(
    (Object.keys(CAPABILITY_FAMILIES) as Capability[]).map(name => [
      name,
      { enabled: !off.includes(name), family: CAPABILITY_FAMILIES[name] },
    ])
  );
  return {
    url: '**/api/v1/config',
    json: {
      ...appConfig,
      features: {
        ...appConfig.features,
        heartbeat_enabled: true,
        workbench_enabled: true,
        home_address_enabled: true,
      },
      capabilities,
    },
  };
}

const personality = (
  code: string,
  emoji: string,
  title: string,
  description: string,
  is_default = false
) => ({ id: `p-${code}`, code, emoji, is_default, title, description });
// The catalogue's own words, as the reference seed writes them: a card is as tall as its
// sentence, and a made-up short one proved nothing of the page (a step that fitted with it
// scrolled with the real ones). The other languages' are as long, to a few letters.
const CYNIC = personality(
  'cynic',
  '😏',
  'Cynique',
  'Rebelle caustique, humour noir et vérités percutantes.',
  true
);
const PERSONALITIES = [
  CYNIC,
  personality('normal', '⚖️', 'Normal', 'Neutre et factuel, adapté à toutes les situations.'),
  personality(
    'enthusiastic',
    '🎉',
    'Enthousiaste',
    "Dynamique et motivé, débordant d'énergie positive !"
  ),
  personality('friend', '🤝', 'Ami', 'Ton meilleur ami depuis toujours, chaleureux et complice.'),
  personality(
    'philosopher',
    '🤔',
    'Philosophe',
    'Réflexion approfondie, perspectives nuancées et sagesse.'
  ),
  personality(
    'professor',
    '🎓',
    'Professeur',
    'Pédagogue et bienveillant, explications claires et structurées.'
  ),
];

/** A new account, as the server creates one: nothing chosen, costs not displayed. */
const NEWCOMER: Partial<TestUser> = {
  language: 'fr',
  full_name: 'Alex Martin',
  onboarding_completed: false,
  tokens_display_enabled: false,
  icon_style: 'lucide',
};

interface Account {
  /** What `/auth/me` answers now: the server keeps what a write gave it. */
  user: TestUser & { color_theme: string };
  /** Every request that is not a read, in order: `METHOD path`. */
  writes: string[];
  /** What the chat was asked to send. */
  sent: ChatBody[];
}

/**
 * The server of a newcomer: it keeps the end of the tour, the colour and the
 * personality it is given, and answers them back, as the real one does.
 */
async function newcomer(
  mockApi: (routes: MockRoute[]) => Promise<void>,
  authenticate: (overrides?: Partial<TestUser>) => Promise<TestUser>,
  page: Page,
  off: readonly Capability[] = [],
  /** What this account holds that a newborn one does not (a display mode). */
  holds: Partial<TestUser> = {}
): Promise<Account> {
  const born = { ...NEWCOMER, ...holds };
  const account: Account = {
    user: { ...makeTestUser(born), color_theme: 'default' },
    writes: [],
    sent: [],
  };
  let personalityId: string | null = null;
  await authenticate(born);
  page.on('request', (request: Request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== 'GET' && path.includes('/api/v1/'))
      account.writes.push(`${request.method()} ${path.replace(/^.*\/api\/v1/, '')}`);
  });
  await mockApi([
    instance(off),
    { url: '**/api/v1/auth/me', handler: route => route.fulfill({ json: account.user }) },
    {
      url: '**/api/v1/auth/me/onboarding-preference',
      method: 'PATCH',
      handler: async route => {
        account.user = { ...account.user, onboarding_completed: true };
        await route.fulfill({ json: { onboarding_completed: true } });
      },
    },
    {
      url: /\/api\/v1\/users\/[^/]+$/,
      method: 'PATCH',
      handler: async route => {
        account.user = { ...account.user, ...(route.request().postDataJSON() as object) };
        await route.fulfill({ json: account.user });
      },
    },
    { url: '**/api/v1/personalities', json: { personalities: PERSONALITIES, total: 6 } },
    {
      url: '**/api/v1/personalities/current',
      handler: async route => {
        if (route.request().method() === 'PATCH') {
          personalityId = (route.request().postDataJSON() as { personality_id: string })
            .personality_id;
        }
        const chosen = PERSONALITIES.find(item => item.id === personalityId) ?? null;
        await route.fulfill({
          json: { personality_id: personalityId, personality: chosen ?? CYNIC },
        });
      },
    },
    ...chatRoutes(account.sent),
  ]);
  return account;
}

const tourOf = (page: Page) => page.getByRole('dialog');
const onward = (page: Page) =>
  tourOf(page).getByRole('button', { name: /^(Commencer la visite|Continuer)$/ });

/** Walks from the step being read to the step of that title. */
async function openStep(page: Page, title: string) {
  const heading = tourOf(page).getByRole('heading', { level: 2, name: title });
  for (let turns = 0; turns < 8 && !(await heading.isVisible()); turns += 1) {
    await onward(page).click();
  }
  await expect(heading).toBeVisible();
}

/** How far the dialogue's content runs past its own width, in pixels. */
const sideways = (page: Page) =>
  page.evaluate(() => {
    const frame = document.querySelector('.tour-frame');
    if (!frame) throw new Error('the tour is not open');
    const box = frame.getBoundingClientRect();
    const past = [...frame.querySelectorAll('*')].map(node => {
      const rect = node.getBoundingClientRect();
      return rect.width > 0 ? Math.max(rect.right - box.right, box.left - rect.left) : 0;
    });
    return Math.round(Math.max(frame.scrollWidth - frame.clientWidth, ...past));
  });

/**
 * The boxes of the tour that hold more than they show: a word past its chip's
 * edge, a button wider than its card, a tag cut by its frame. Nothing scrolls
 * sideways for any of them, so `sideways` sees none; only the innermost box is
 * named, with its first words.
 */
const squeezed = (page: Page) =>
  page.evaluate(() => {
    const frame = document.querySelector('.tour-frame');
    if (!frame) throw new Error('the tour is not open');
    const holdsTooMuch = (node: Element) => {
      // Not a box of words: a drawing, a text for readers alone, and the companion with whatever
      // holds it (it is drawn on layers wider than itself, which is where it moves; the narrow
      // frame keeps them inside, and `sideways` holds that).
      if (node.closest('svg, .sr-only, .tour-figure') || node.querySelector('.tour-figure')) {
        return false;
      }
      const style = getComputedStyle(node);
      if (style.display === 'inline' || style.display === 'contents') return false;
      if (style.visibility === 'hidden' || node.clientWidth === 0) return false;
      return node.scrollWidth - node.clientWidth > 1;
    };
    const found = [...frame.querySelectorAll('*')].filter(holdsTooMuch);
    return found
      .filter(node => !found.some(other => other !== node && node.contains(other)))
      .map(node => `« ${(node.textContent ?? '').trim().slice(0, 40)} »`);
  });

/** The account's language, as the server spells it. */
const LANGUAGES = ['fr', 'en', 'de', 'es', 'it', 'zh-CN'] as const;
const routeOf = (language: (typeof LANGUAGES)[number]) => (language === 'zh-CN' ? 'zh' : language);

/** The steps of an instance that offers everything, by what the page calls them. */
const STEP_IDS = ['welcome', 'loop', 'memory', 'signal', 'tone', 'look', 'plan', 'start'] as const;
const stepOf = (page: Page, id: (typeof STEP_IDS)[number]) =>
  tourOf(page).locator(`[data-step="${id}"]`);
/** The way on, in whatever language it is written. */
const wayOn = (page: Page) => tourOf(page).locator('.tour-nav-primary');

/** Walks from the first step to that one, reading no word of the page. */
async function walkTo(page: Page, id: (typeof STEP_IDS)[number]) {
  for (const step of STEP_IDS) {
    await expect(stepOf(page, step)).toBeVisible({ timeout: 30_000 });
    if (step === id) return;
    await wayOn(page).click();
  }
}

const STEP_TITLES = [
  'Faisons connaissance.',
  'Tu demandes, je prépare, tu décides.',
  'Je retiens ce qui compte pour toi.',
  'Je te fais signe au bon moment.',
  'Choisis ma façon de te parler.',
  'Mon visage, tes couleurs.',
  'Commence par l’essentiel.',
  'Ta première demande.',
] as const;

test.describe('the guided tour of a new account', () => {
  test('a newcomer walks the steps and lands in the chat with a sentence written', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const account = await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');

    const tour = tourOf(page);
    await expect(tour.getByRole('heading', { level: 2, name: STEP_TITLES[0] })).toBeVisible({
      timeout: 30_000,
    });
    await expect(tour.getByText('Étape 1 sur 8')).toBeVisible();
    // The person is greeted by the first name the account holds.
    await expect(tour.getByText(/Bonjour Alex/).first()).toBeAttached();

    for (const [rank, title] of STEP_TITLES.entries()) {
      await expect(tour.getByRole('heading', { level: 2, name: title })).toBeFocused();
      await expect(tour.getByText(`Étape ${rank + 1} sur 8`)).toBeVisible();
      if (rank < STEP_TITLES.length - 1) await onward(page).click();
    }

    // Walking the tour to its end wrote nothing: every step so far was a demonstration.
    expect(account.writes).toEqual([]);

    await tour.getByRole('button', { name: 'Ouvrir le chat' }).click();

    await page.waitForURL(/\/dashboard\/chat/, { timeout: 30_000 });
    await expect(page.getByRole('textbox').first()).toHaveValue('Que sais-tu faire ?');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    // One record of the end (the chat page then makes its own calls), and nothing sent: the
    // sentence waits for the person.
    expect(account.writes.filter(write => write.includes('onboarding-preference'))).toEqual([
      'PATCH /auth/me/onboarding-preference',
    ]);
    expect(account.sent).toEqual([]);
  });

  test('an instance without the memory offers seven steps and never names it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await newcomer(mockApi, authenticate, page, ['memory']);
    await page.goto('/fr/dashboard');

    const tour = tourOf(page);
    await expect(tour.getByText('Étape 1 sur 7')).toBeVisible({ timeout: 30_000 });
    // The welcome's own paragraph and programme say nothing of what will not be shown.
    await expect(tour.getByText(/retiens|mémoire|souviens/i)).toHaveCount(0);

    await onward(page).click();
    await onward(page).click();

    await expect(tour.getByRole('heading', { level: 2, name: STEP_TITLES[3] })).toBeVisible();
    await expect(tour.getByText('Étape 3 sur 7')).toBeVisible();
  });

  test('a colour chosen in the tour is still the application’s after a reload', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const account = await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');
    await openStep(page, STEP_TITLES[5]);

    await tourOf(page).getByRole('button', { name: 'Sauge' }).click();

    await expect(page.locator('html')).toHaveAttribute('data-theme', 'forest');
    await expect
      .poll(() => account.user.color_theme, { message: 'the colour is the account’s' })
      .toBe('forest');

    // A colour kept by the browser alone would be undone here: the layout applies the account's.
    await page.evaluate(() => localStorage.removeItem('color-theme'));
    await page.reload();

    await expect(page.locator('html')).toHaveAttribute('data-theme', 'forest');
  });

  test('a companion chosen in the tour presents it at once, and is this device’s', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const account = await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');
    await openStep(page, STEP_TITLES[5]);

    await tourOf(page).getByRole('button', { name: 'Oscar 3D' }).click();

    await expect(tourOf(page).getByRole('button', { name: 'Oscar 3D' })).toHaveAttribute(
      'aria-current',
      'true'
    );
    await expect(
      tourOf(page).getByText('Me voici en Oscar 3D.', { exact: false }).first()
    ).toBeAttached();
    const kept = await page.evaluate(
      () => JSON.parse(localStorage.getItem('lia_eyes_widget_prefs') ?? '{}').state?.style
    );
    expect(kept).toBe('oscar3d');
    expect(account.writes).toEqual([]);
  });

  test('a tone chosen in the tour is written through the personality’s own door', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const account = await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');
    await openStep(page, STEP_TITLES[4]);
    const tour = tourOf(page);
    // The instance's default is in force for an account that chose nothing.
    await expect(tour.getByRole('button', { name: 'Cynique' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );

    await tour.getByRole('button', { name: 'Ami', exact: true }).click();

    await expect(tour.getByRole('button', { name: 'Ami', exact: true })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(account.writes).toEqual(['PATCH /personalities/current']);
  });

  test('« Passer la visite » ends it once and for all', async ({ page, authenticate, mockApi }) => {
    const account = await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');
    await expect(tourOf(page)).toBeVisible({ timeout: 30_000 });

    await tourOf(page).getByRole('button', { name: 'Passer la visite' }).click();

    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect(account.writes).toEqual(['PATCH /auth/me/onboarding-preference']);

    await page.reload();
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });

  test('the demonstrations ask nothing of the server, and show no cost to an account that hides it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const account = await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');
    const tour = tourOf(page);

    await openStep(page, STEP_TITLES[1]);
    await tour.getByRole('button', { name: 'Confirmer' }).click();
    await expect(tour.getByText('Mail envoyé')).toBeVisible();
    await expect(tour.getByText(/tokens|€/)).toHaveCount(0);

    await openStep(page, STEP_TITLES[2]);
    await tour.getByRole('button', { name: 'Effacer ce souvenir' }).click();
    await expect(tour.getByRole('button', { name: 'Rétablir' })).toBeFocused();

    await openStep(page, STEP_TITLES[3]);
    await tour.getByRole('button', { name: 'Peu utile' }).click();
    await expect(tour.getByText('C’est noté, je m’ajuste.')).toBeVisible();

    expect(account.writes).toEqual([]);
  });

  // Each language, at both phone widths: in French alone this journey saw none of what German
  // cut (a gesture's name past its chip, a button wider than its card and the step with it).
  for (const language of LANGUAGES) {
    for (const width of [390, 320] as const) {
      test(`in ${language} at ${width} px no step scrolls sideways, no box is squeezed and the way on stays in sight`, async ({
        page,
        authenticate,
        mockApi,
      }) => {
        await page.setViewportSize({ width, height: width === 390 ? 844 : 640 });
        await newcomer(mockApi, authenticate, page, [], { language });
        await page.goto(`/${routeOf(language)}/dashboard`);

        for (const [rank, step] of STEP_IDS.entries()) {
          await expect(stepOf(page, step)).toBeVisible({ timeout: 30_000 });
          expect(await sideways(page), `${step}, sideways`).toBeLessThanOrEqual(0);
          expect(await squeezed(page), `${step}, squeezed`).toEqual([]);
          await expect(wayOn(page)).toBeInViewport();
          if (rank < STEP_IDS.length - 1) await wayOn(page).click();
        }
      });
    }
  }

  // The page being shown has a room of its own: it answers a touch where the person looks, a
  // sentence of one line or of four moves nothing of the map under the finger, and the card
  // never stands over the first pages (it did on a small phone, in German, where the words
  // above the map are longest).
  for (const [language, width, height] of [
    ['fr', 1440, 900],
    ['fr', 390, 844],
    ['fr', 320, 640],
    ['de', 320, 640],
  ] as const) {
    test(`on the plan in ${language} at ${width} px a page touched answers in sight, moves nothing of the map and covers none of the first pages`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      await page.setViewportSize({ width, height });
      await newcomer(mockApi, authenticate, page, [], { language });
      await page.goto(`/${routeOf(language)}/dashboard`);
      await walkTo(page, 'plan');

      const map = tourOf(page).locator('.tour-plan');
      const pages = map.locator('.tour-plan-pages button');
      const shown = tourOf(page).getByTestId('plan-detail');
      // How far the card stands over the first section of the map, in pixels.
      const overFirstPages = () =>
        page.evaluate(() => {
          const first = document.querySelector('.tour-plan-group');
          const card = document.querySelector('[data-testid="plan-detail"]');
          if (!first || !card) throw new Error('the plan is not open');
          return Math.round(
            first.getBoundingClientRect().bottom - card.getBoundingClientRect().top
          );
        });
      expect(await overFirstPages(), 'at arrival').toBeLessThanOrEqual(0);
      // Where each page stands in the map, whatever the body has scrolled.
      const places = () =>
        page.evaluate(() => {
          const map = document.querySelector('.tour-plan');
          if (!map) throw new Error('the plan is not open');
          const origin = map.getBoundingClientRect();
          return [...map.querySelectorAll('.tour-plan-pages button')].map(button => {
            const box = button.getBoundingClientRect();
            return [Math.round(box.left - origin.left), Math.round(box.top - origin.top)];
          });
        });
      const before = await places();
      expect(before.length).toBeGreaterThan(5);

      for (const name of await pages.allTextContents()) {
        await map.getByRole('button', { name, exact: true }).click();
        await expect(shown).toContainText(name);
        await expect(shown).toBeInViewport({ ratio: 0.99 });
        expect(await places(), `after « ${name} »`).toEqual(before);
        expect(await overFirstPages(), `after « ${name} »`).toBeLessThanOrEqual(0);
      }
    });
  }

  test('at 320 px the three answers of the draft keep their padding', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 320, height: 640 });
    await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');
    await openStep(page, STEP_TITLES[1]);

    const squeezed = await page.evaluate(() =>
      [...document.querySelectorAll('.tour-draft-answers button')]
        .filter(button => button.scrollWidth > button.clientWidth)
        .map(button => button.textContent)
    );

    expect(squeezed).toEqual([]);
  });

  // A laptop's window: every step is read whole, in each language. The tones' cards, a sentence
  // each, made their step 45 px taller than the frame in German before they had the wider column.
  for (const language of LANGUAGES) {
    test(`in ${language} at 1440 × 900 no step scrolls`, async ({
      page,
      authenticate,
      mockApi,
    }) => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await newcomer(mockApi, authenticate, page, [], { language });
      await page.goto(`/${routeOf(language)}/dashboard`);

      for (const [rank, step] of STEP_IDS.entries()) {
        await expect(stepOf(page, step)).toBeVisible({ timeout: 30_000 });
        const hidden = await page.evaluate(() => {
          const body = document.querySelector('.tour-body');
          if (!body) throw new Error('the tour is not open');
          return body.scrollHeight - body.clientHeight;
        });
        expect(hidden, `${step}, hidden under the frame`).toBeLessThanOrEqual(0);
        expect(await squeezed(page), `${step}, squeezed`).toEqual([]);
        if (rank < STEP_IDS.length - 1) await wayOn(page).click();
      }
    });
  }

  test('at 1366 × 700 no scene overflows its stage: the body scrolls instead', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 1366, height: 700 });
    await newcomer(mockApi, authenticate, page);
    await page.goto('/fr/dashboard');
    await expect(tourOf(page)).toBeVisible({ timeout: 30_000 });

    for (const title of STEP_TITLES) {
      await openStep(page, title);
      const spill = await page.evaluate(() => {
        const stage = document.querySelector('.tour-stage');
        if (!stage) return 0;
        const floor = stage.getBoundingClientRect().bottom;
        return Math.round(
          Math.max(
            0,
            ...[...stage.children].map(child => child.getBoundingClientRect().bottom - floor)
          )
        );
      });
      expect(spill, `« ${title} »`).toBeLessThanOrEqual(0);
      expect(await sideways(page), `« ${title} »`).toBeLessThanOrEqual(0);
    }
  });

  // The display mode is the account's: the application draws what the account holds.
  for (const theme of ['light', 'dark', 'oled'] as const) {
    test(`no accessibility violation on its steps, ${theme}`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await newcomer(mockApi, authenticate, page, [], { theme });
      await page.goto('/fr/dashboard');
      await expect(tourOf(page)).toBeVisible({ timeout: 30_000 });
      await expect(page.locator('html')).toHaveClass(
        theme === 'light' ? /^(?!.*\bdark\b)/ : /\bdark\b/
      );

      for (const title of STEP_TITLES) {
        await openStep(page, title);
        const { blocking, summary } = await scanPage(
          page,
          testInfo,
          `tour ${theme} ${title}`,
          '[role="dialog"]'
        );
        expect(blocking, summary).toEqual([]);
      }
    });
  }
});

test.describe('the guided tour, replayed from the help page', () => {
  // The account finished the tour: a replay has nothing to record, so none of its ways out
  // waits for the server, and closing it gives the keyboard back to the button that opened it.
  test('opens on demand, records nothing, and gives the keyboard back', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const account = await newcomer(mockApi, authenticate, page, [], {
      onboarding_completed: true,
    });
    await page.goto('/fr/dashboard/faq');

    const replay = page.getByRole('button', { name: 'Revoir la visite guidée' });
    await expect(replay).toBeVisible({ timeout: 30_000 });
    // Nothing opens by itself for an account that finished the tour.
    await expect(page.getByRole('dialog')).toHaveCount(0);

    await replay.click();
    await expect(tourOf(page).getByRole('heading', { level: 2, name: STEP_TITLES[0] })).toBeVisible(
      { timeout: 30_000 }
    );

    await tourOf(page).getByRole('button', { name: 'Passer la visite' }).click();

    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect(account.writes).toEqual([]);
    await expect(replay).toBeFocused();
  });
});
