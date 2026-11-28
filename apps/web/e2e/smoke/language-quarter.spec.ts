/**
 * The Language Quarter v2 (ADR-396) through the production dashboard, with HTTP alone replaced:
 * a first profile, a situation prepared for free, its card written on request, a conversation
 * with a discreet note and the coach's help beside it, then the debrief. Also the refusals said
 * in the person's words, a failed read said with a way back, and the World's counters opening
 * the quarter on their venue.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { appConfig } from '../fixtures/dashboard-shell';
import {
  COFFEE_CARD,
  ITALIAN_QUARTER,
  LANGUAGE_CATALOG,
  coffeeDebrief,
  languageAttempt,
  languageStoreRoutes,
  learner,
  notebookEntry,
  quarterFromCast,
  reviewQueue,
} from '../fixtures/language';
import { look, pick, receipt, unmockedCalls, workspaceRoute } from '../fixtures/language-journey';
import { installInertWorldAdmission } from '../fixtures/world-session';
import { enterWorld, revealWorldActions, revealWorldControls } from '../fixtures/world-admission';
import { WORLD } from '../../src/features/world/definition';
import { QUARTER_FOLK } from '../../src/features/world/quarter-folk';
import en from '../../locales/en/translation.json';
import type { LanguageLearner, LearnerProfileRequest } from '../../src/types/language';
import type {
  TrainingAttempt,
  TrainingControl,
  TrainingCreate,
  TrainingRun,
  TrainingRunRequest,
} from '../../src/types/training';

const LQ = en.languageQuarter;
const COFFEE_TITLE = LQ.situations.order_coffee.title;
const SITUATION_TITLES = new Map(
  Object.entries(LQ.situations).map(([key, value]) => [key, value.title])
);
const ANSWERED: TrainingRun = {
  id: 'paid',
  attempt_id: languageAttempt().id,
  phase: 'closed',
  outcome: 'answered',
  revoked: false,
  usage_state: 'available',
  cost_eur: '0.002',
  decision_available: true,
  failure_code: null,
};

test('an unavailable session keeps the learner reply and offers a focused read-only retry', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  await minimizeCompanion(page);
  const current = languageAttempt({ phase: 'practising', card: COFFEE_CARD });
  let unavailable = false;
  const writes: string[] = [];
  page.on('request', request => {
    if (request.method() !== 'GET' && /\/api\/v1\/(training|language)\//.test(request.url()))
      writes.push(request.url());
  });
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes({ learners: [learner()] }),
    workspaceRoute(() => current),
    {
      url: '**/api/v1/training/attempts/' + current.id,
      handler: route =>
        route.fulfill({
          status: unavailable ? 503 : 200,
          json: unavailable ? { detail: 'controlled_unavailable' } : current,
        }),
    },
  ]);
  await page.goto('/en/dashboard/language');
  const reply = page.getByRole('textbox', {
    name: LQ.session.reply.replace('{{language}}', LQ.names.it),
  });
  await reply.fill('Vorrei un caffè');
  unavailable = true;
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect(page.getByRole('alert').filter({ hasText: LQ.errors.read })).toBeVisible();
  await expect(reply).toHaveValue('Vorrei un caffè');
  await expect(page.getByRole('button', { name: LQ.session.send, exact: true })).toBeDisabled();
  unavailable = false;
  await page.getByRole('button', { name: LQ.errors.retry }).click();
  await expect(page.getByRole('alert').filter({ hasText: LQ.errors.read })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: LQ.title, exact: true })).toBeFocused();
  await expect(reply).toHaveValue('Vorrei un caffè');
  await expect(page.getByRole('button', { name: LQ.session.send, exact: true })).toBeEnabled();
  expect(writes).toEqual([]);
});

/** What each paid request writes on the session, as the server would. */
function answer(attempt: TrainingAttempt, request: TrainingRunRequest, now: string): void {
  if (request.purpose === 'prepare') attempt.card = COFFEE_CARD;
  if (request.purpose === 'actor') {
    attempt.evidence = [
      {
        id: 'learner-1',
        sequence: 1,
        speaker: 'person',
        provenance: 'typed',
        text: request.text ?? '',
        created_at: now,
      },
      {
        id: 'partner-1',
        sequence: 2,
        speaker: 'actor',
        provenance: 'generated',
        text: 'Subito! Un cornetto con il caffè?',
        created_at: now,
      },
    ];
    attempt.inline_notes = [
      {
        evidence_id: 'learner-1',
        quote: 'Io voglio',
        correction: 'Vorrei',
        explanation: 'The conditional is the polite way to order.',
      },
    ];
  }
  if (request.purpose === 'help')
    attempt.help = [
      {
        execution_id: 'help-1',
        kind: 'hint',
        question: '',
        answer: 'Ask what pastries they have today.',
        examples: ['Che cornetti avete?'],
      },
    ];
  if (request.purpose === 'feedback') attempt.debriefs = [coffeeDebrief(attempt.revision)];
}

test('a first learner prepares a café situation, practises it and reads the debrief', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  // Every stage is looked at in three themes and two sizes.
  test.setTimeout(300_000);
  await authenticate();
  await minimizeCompanion(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  const leaks = unmockedCalls(page);
  const people = { learners: [] as LanguageLearner[] };
  let attempt: TrainingAttempt | null = null;
  const saved: LearnerProfileRequest[] = [];
  const created: TrainingCreate[] = [];
  const runs: string[] = [];
  const effects: string[] = [];
  let grants = 0;
  page.on('request', request => {
    if (request.method() === 'POST' && /chat\/stream|reminders|live\/sessions/.test(request.url()))
      effects.push(request.url());
  });
  const id = languageAttempt().id;
  const endpoint = '**/api/v1/training/attempts/' + id;
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes(people),
    {
      url: '**/api/v1/language/learners/it',
      method: 'PUT',
      handler: route => {
        const request: LearnerProfileRequest = route.request().postDataJSON();
        saved.push(request);
        const profile = learner({
          level: request.level,
          explanation_language: request.explanation_language,
          variant: request.variant ?? 'it-IT',
          goals: request.goals,
        });
        people.learners = [profile];
        return route.fulfill({ json: profile });
      },
    },
    workspaceRoute(() => attempt),
    {
      url: '**/api/v1/training/language/grants',
      method: 'POST',
      handler: route => {
        grants++;
        return route.fulfill({
          json: {
            resource_id: id,
            grant: 'fixture',
            expires_at: new Date(Date.now() + 60000).toISOString(),
          },
        });
      },
    },
    {
      url: '**/api/v1/training/language/attempts',
      method: 'POST',
      handler: route => {
        const request: TrainingCreate = route.request().postDataJSON();
        created.push(request);
        attempt = languageAttempt({ preparation: request.preparation, modality: request.modality });
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
    { url: endpoint, handler: route => route.fulfill({ json: attempt }) },
    {
      url: endpoint + '/controls',
      method: 'POST',
      handler: route => {
        const request: TrainingControl = route.request().postDataJSON();
        if (!attempt) return route.fulfill({ status: 404 });
        attempt.phase = request.action === 'start' ? 'practising' : 'review';
        attempt.revision++;
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
    {
      url: endpoint + '/runs',
      method: 'POST',
      handler: route => {
        const request: TrainingRunRequest = route.request().postDataJSON();
        if (!attempt) return route.fulfill({ status: 404 });
        expect(request.revision).toBe(attempt.revision);
        runs.push(request.purpose);
        attempt.revision++;
        answer(attempt, request, new Date().toISOString());
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
    { url: '**/api/v1/training/commands/*/run', json: ANSWERED },
  ]);

  await page.goto('/en/dashboard/language');
  const area = page.getByRole('region', { name: LQ.title });

  // First use: the language, its variant and the level every session follows.
  await expect(area.getByRole('heading', { name: LQ.learner.firstTitle })).toBeVisible();
  await area.getByRole('combobox', { name: LQ.learner.practise }).selectOption('it');
  await pick(area.getByRole('radio', { name: new RegExp('^A2 · ' + LQ.levels.A2.name) }));
  await area.getByRole('textbox', { name: LQ.learner.goals }).fill('  A week in Bologna  ');
  await look(page, testInfo, 'learner-setup');
  await area.getByRole('button', { name: LQ.learner.start }).click();
  expect(saved).toEqual([
    {
      level: 'A2',
      explanation_language: 'en',
      variant: 'it-IT',
      goals: 'A week in Bologna',
      revision: null,
    },
  ]);

  // The catalogue: the situations from the easiest, each saying how its level fits.
  await expect(area.getByRole('heading', { name: LQ.catalogue.title })).toBeVisible();
  const coffee = area.getByRole('button', { name: new RegExp(LQ.situations.order_coffee.title) });
  await expect(coffee).toContainText('A1 · ' + LQ.catalogue.fit.below);
  await look(page, testInfo, 'catalogue');
  await coffee.click();

  // Preparing is free: nothing is asked of a model before the card.
  await expect(area.getByRole('heading', { name: LQ.situations.order_coffee.title })).toBeVisible();
  await pick(area.getByRole('radio', { name: new RegExp(LQ.prepare.inline) }));
  await look(page, testInfo, 'prepare-situation');
  await area.getByRole('button', { name: LQ.prepare.create }).click();
  await expect(area.getByRole('button', { name: LQ.prepare.card })).toBeVisible();
  expect(grants).toBe(1);
  expect(runs).toEqual([]);
  expect(created[0].modality).toBe('written');
  expect(created[0].preparation.immersion).toEqual(
    expect.objectContaining({
      language: 'it',
      variant: 'it-IT',
      level: 'A2',
      activity: 'situation',
      situation: 'order_coffee',
      corrections: 'inline',
      goals: 'A week in Bologna',
    })
  );

  // The card is written on request, then read before the conversation.
  await area.getByRole('button', { name: LQ.prepare.card }).click();
  await expect(area.getByText(COFFEE_CARD.starter)).toBeVisible();
  await expect(area.getByText(COFFEE_CARD.starter)).toHaveAttribute('lang', 'it');
  await expect(area.getByText(COFFEE_CARD.vocabulary[0].term)).toBeVisible();
  await look(page, testInfo, 'card');
  await area.getByRole('button', { name: LQ.controls.start }).click();

  // The conversation, the card's objectives and the coach beside it.
  const reply = area.getByRole('textbox', {
    name: LQ.session.reply.replace('{{language}}', LQ.names.it),
  });
  await reply.fill('Io voglio un caffè');
  await area.getByRole('button', { name: LQ.session.send, exact: true }).click();
  await expect(area.getByText('Subito! Un cornetto con il caffè?')).toBeVisible();
  await expect(reply).toHaveValue('');
  // The note sits under the learner's turn, never in the partner's mouth.
  const learnerTurn = area.getByRole('listitem').filter({ hasText: 'Io voglio un caffè' });
  await expect(learnerTurn.getByText('Vorrei', { exact: true })).toBeVisible();
  await area.getByRole('button', { name: LQ.help.kinds.hint }).click();
  await expect(area.getByText('Ask what pastries they have today.')).toBeVisible();
  await expect(area.getByText('Che cornetti avete?')).toHaveAttribute('lang', 'it');
  await look(page, testInfo, 'practise');

  // Stopped, the debrief is asked for once and read as a teacher writes it.
  await area.getByRole('button', { name: LQ.controls.stop }).click();
  await area.getByRole('button', { name: LQ.debrief.request }).click();
  const debrief = coffeeDebrief(0).debrief;
  await expect(area.getByText(debrief.summary)).toBeVisible();
  await expect(area.getByRole('heading', { name: LQ.debrief.corrections, level: 3 })).toBeVisible();
  await expect(area.getByText(LQ.debrief.categories.register, { exact: true })).toBeVisible();
  await expect(area.getByText(LQ.debrief.verdicts.no_evidence, { exact: true })).toBeVisible();
  await look(page, testInfo, 'debrief');
  // Reflow: the narrowest supported width still scrolls only down.
  await page.setViewportSize({ width: 320, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.setViewportSize({ width: 1280, height: 900 });

  // The history lists the session under its own language.
  await area.getByRole('tab', { name: LQ.tabs.history }).click();
  await expect(
    area
      .getByRole('tabpanel', { name: LQ.tabs.history })
      .getByRole('heading', { name: COFFEE_TITLE })
  ).toBeVisible();
  await look(page, testInfo, 'history');

  expect(runs).toEqual(['prepare', 'actor', 'help', 'feedback']);
  expect(effects).toEqual([]);
  expect(leaks).toEqual([]);
});

test('each other way in prepares its own form, and nothing is spent before the card', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  test.setTimeout(300_000);
  await authenticate();
  await minimizeCompanion(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  const leaks = unmockedCalls(page);
  const due = [
    notebookEntry('e1', 'il binario', 'the platform'),
    notebookEntry('e2', 'la coincidenza', 'the connection'),
    notebookEntry('e3', 'il supplemento', 'the surcharge'),
  ];
  const writes: string[] = [];
  page.on('request', request => {
    if (request.method() !== 'GET' && request.url().includes('/api/v1/'))
      writes.push(request.url());
  });
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes({ learners: [learner()] }, { queue: reviewQueue(due) }),
    workspaceRoute(() => null),
  ]);
  await page.goto('/en/dashboard/language');
  const area = page.getByRole('region', { name: LQ.title });
  const way = (title: string) => area.getByRole('button', { name: new RegExp(title) });

  // A situation of the person's own: the scene and the objective, both required.
  await way(LQ.catalogue.custom.title).click();
  const setting = area.getByRole('textbox', { name: LQ.prepare.setting });
  await setting.fill('At the market in Bologna');
  await look(page, testInfo, 'prepare-custom');
  await area.getByRole('button', { name: en.common.cancel, exact: true }).click();

  // Someone of the quarter: its keepers by venue, its residents by what they do.
  await way(LQ.catalogue.encounter.title).click();
  const who = area.getByRole('combobox', { name: LQ.prepare.character });
  const keeper = ITALIAN_QUARTER.venues[1].keeper.name + ' — ' + LQ.venues.cafe;
  await expect(who.getByRole('option', { name: keeper })).toBeAttached();
  const resident = ITALIAN_QUARTER.residents[0].name + ' — ' + LQ.residents.painter;
  await expect(who.getByRole('option', { name: resident })).toBeAttached();
  await expect(area.getByRole('combobox', { name: LQ.prepare.opener })).toHaveCount(0);
  await look(page, testInfo, 'prepare-encounter');
  await area.getByRole('button', { name: en.common.cancel, exact: true }).click();

  // A review conversation brings the due words back, written in Italian.
  const review = way(LQ.catalogue.review.title);
  await expect(review).toContainText(LQ.catalogue.review.due_other.replace('{{count}}', '3'));
  await review.click();
  for (const entry of due)
    await expect(area.getByText(entry.term, { exact: true })).toHaveAttribute('lang', 'it');
  await look(page, testInfo, 'prepare-review');

  expect(writes).toEqual([]);
  expect(leaks).toEqual([]);
});

test('a refused profile change is said, and the form starts again from the stored profile', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  await minimizeCompanion(page);
  const leaks = unmockedCalls(page);
  const people = { learners: [learner()] };
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes(people),
    workspaceRoute(() => null),
    {
      url: '**/api/v1/language/learners/it',
      method: 'PUT',
      handler: route => {
        // Someone changed the profile on another device in the meantime.
        people.learners = [learner({ level: 'B1', revision: 2 })];
        return route.fulfill({
          status: 409,
          json: { detail: { error_code: 'language_learner_revision_conflict' } },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/language');
  const area = page.getByRole('region', { name: LQ.title });
  await area
    .getByRole('button', { name: LQ.languages.settings.replace('{{language}}', LQ.names.it) })
    .click();
  await pick(area.getByRole('radio', { name: new RegExp('^C1 · ' + LQ.levels.C1.name) }));
  await area.getByRole('button', { name: LQ.learner.save }).click();

  await expect(area.getByRole('alert')).toHaveText(LQ.errors.language_learner_revision_conflict);
  // The form now shows the profile as it is stored: B1, at its new revision.
  await expect(
    area.getByRole('radio', { name: new RegExp('^B1 · ' + LQ.levels.B1.name) })
  ).toBeChecked();
  expect(leaks).toEqual([]);
});

test('a failed read is said with a way to read again', async ({ page, authenticate, mockApi }) => {
  await authenticate();
  await minimizeCompanion(page);
  const leaks = unmockedCalls(page);
  const people = { learners: [learner()] };
  let reads = 0;
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes(people, {
      catalog: {
        url: '**/api/v1/language/catalog',
        handler: route => {
          reads++;
          return reads === 1
            ? route.fulfill({ status: 503, json: { detail: 'unavailable' } })
            : route.fulfill({ json: LANGUAGE_CATALOG });
        },
      },
    }),
    workspaceRoute(() => null),
  ]);
  await page.goto('/en/dashboard/language');
  const area = page.getByRole('region', { name: LQ.title });

  await expect(area.getByRole('alert')).toContainText(LQ.errors.read);
  await area.getByRole('button', { name: LQ.errors.retry }).click();

  await expect(area.getByRole('heading', { name: LQ.catalogue.title })).toBeVisible();
  await expect(area.getByRole('alert')).toHaveCount(0);
  expect(leaks).toEqual([]);
});

test('the quarter language can be changed from World Actions in the atrium', async ({
  page,
  authenticate,
  mockApi,
}) => {
  const user = await authenticate();
  await installInertWorldAdmission(page, user.id, { spawn: WORLD.spawn });
  await mockApi([
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, world_enabled: true, language_quarter_enabled: true },
      },
    },
    ...languageStoreRoutes({
      learners: [learner(), learner({ language: 'de', variant: 'de-DE' })],
    }),
    { url: '**/api/v1/language/quarter?language=de', json: quarterFromCast('de') },
  ]);
  await page.goto('/en/dashboard/world');
  await enterWorld(page);
  await revealWorldActions(page);
  const actions = page.getByRole('region', { name: en.world.device.tools, exact: true });
  const title = en.world.quarter_language.title;
  const selector = actions.getByRole('button', { name: title, exact: true });
  await expect(selector).toHaveText(title);
  await selector.click();
  const dialog = page.getByRole('dialog', { name: title, exact: true });
  const italian = dialog.getByRole('button', { name: LQ.names.it, exact: true });
  const german = dialog.getByRole('button', { name: LQ.names.de, exact: true });
  await expect(italian).toHaveAttribute('aria-pressed', 'true');
  const updated = page.waitForResponse(
    response => response.url().endsWith('/language/quarter?language=de') && response.ok()
  );
  await german.click();
  await updated;
  await expect(german).toHaveAttribute('aria-pressed', 'true');
  await expect(italian).toHaveAttribute('aria-pressed', 'false');
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(selector).toBeFocused();
});

for (const interaction of ['keyboard', 'touch'] as const) {
  test.describe(interaction, () => {
    test.use(
      interaction === 'touch' ? { hasTouch: true, viewport: { width: 390, height: 844 } } : {}
    );
    for (const venue of ['station', 'cafe'] as const) {
      test(
        'the counter of the ' + venue + ' opens the quarter on its situations',
        async ({ page, authenticate, mockApi, apiNetworkGuard, baseURL }, info) => {
          const user = await authenticate();
          await minimizeCompanion(page);
          const counter = WORLD.props.find(prop => prop.key === 'language-' + venue);
          if (!counter) throw new Error('Missing authored counter');
          await installInertWorldAdmission(page, user.id, {
            spawn: {
              x: counter.x + counter.width / 2,
              y: Math.ceil(counter.y + counter.depth) + 0.5,
            },
          });
          if (!baseURL) throw new Error('The World proof requires the configured local server');
          const notifications = apiNetworkGuard.openIdleNotifications(baseURL);
          await mockApi([
            { url: notifications.url, method: 'GET', handler: route => route.continue() },
            {
              url: '**/api/v1/config',
              json: {
                ...appConfig,
                features: {
                  ...appConfig.features,
                  world_enabled: true,
                  language_quarter_enabled: true,
                },
              },
            },
            ...languageStoreRoutes({ learners: [learner()] }),
            workspaceRoute(() => null),
          ]);
          const commands: string[] = [];
          page.on('request', request => {
            if (request.method() === 'POST' && /\/training\/|\/chat\/stream/.test(request.url()))
              commands.push(request.url());
          });
          await page.goto('/en/dashboard/world');
          await page.locator('.world-admission input[type="checkbox"]').check();
          await page.locator('.world-admission button[type="submit"]').click();
          await expect(page.locator('[data-world-status="shared"]')).toBeVisible();
          const action = en.world.interaction_action.replace('{{activity}}', LQ.venues[venue]);
          if (interaction === 'keyboard') await revealWorldControls(page);
          const control = page.getByRole('button', { name: action, exact: true });
          await expect(control).toBeVisible();
          if (interaction === 'touch') await control.tap();
          else {
            await control.focus();
            await page.keyboard.press('Enter');
          }
          const panel = page.locator('[data-world-native-panel]');
          await expect(panel.getByRole('heading', { name: LQ.catalogue.title })).toBeVisible();
          // One visible title: the quarter's own; the panel's names the dialog alone.
          await expect(panel.getByRole('heading', { level: 1, name: LQ.title })).toBeVisible();
          const frame = await panel.locator('[data-world-panel-title]').boundingBox();
          expect(frame?.width ?? 0).toBeLessThanOrEqual(1);
          // The venue's own situations, its filter pressed and removable.
          const only = panel.getByRole('button', {
            name: LQ.catalogue.onlyVenue.replace('{{venue}}', LQ.venues[venue]),
          });
          await expect(only).toHaveAttribute('aria-pressed', 'true');
          const own = LANGUAGE_CATALOG.venues.find(entry => entry.id === venue)?.situations ?? [];
          for (const situation of own) {
            const title = SITUATION_TITLES.get(situation.id);
            if (!title) throw new Error('No title for ' + situation.id);
            await expect(panel.getByRole('button', { name: new RegExp(title) })).toBeVisible();
          }
          await page.screenshot({ path: info.outputPath('world-' + venue + '.png') });
          await page.keyboard.press('Escape');
          await expect(panel).toBeHidden();
          if (interaction === 'keyboard') await expect(control).toBeFocused();
          expect(new URL(page.url()).pathname).toBe('/en/dashboard/world');
          expect(commands).toEqual([]);
          expect(notifications.opened()).toBeGreaterThan(0);
        }
      );
    }

    test('a resident of the square opens a conversation with them, and nothing is spent', async ({
      page,
      authenticate,
      mockApi,
      apiNetworkGuard,
      baseURL,
    }, info) => {
      const user = await authenticate();
      await minimizeCompanion(page);
      const painter = QUARTER_FOLK.find(person => person.id === 'resident.painter');
      if (painter?.post.kind !== 'stand') throw new Error('The painter stands at his easel');
      await installInertWorldAdmission(page, user.id, {
        spawn: { x: painter.post.at.x + 1, y: painter.post.at.y },
      });
      if (!baseURL) throw new Error('The World proof requires the configured local server');
      const notifications = apiNetworkGuard.openIdleNotifications(baseURL);
      await mockApi([
        { url: notifications.url, method: 'GET', handler: route => route.continue() },
        {
          url: '**/api/v1/config',
          json: {
            ...appConfig,
            features: {
              ...appConfig.features,
              world_enabled: true,
              language_quarter_enabled: true,
            },
          },
        },
        ...languageStoreRoutes({ learners: [learner()] }),
        workspaceRoute(() => null),
      ]);
      const commands: string[] = [];
      page.on('request', request => {
        if (request.method() === 'POST' && /\/training\/|\/chat\/stream/.test(request.url()))
          commands.push(request.url());
      });
      await page.goto('/en/dashboard/world');
      await page.locator('.world-admission input[type="checkbox"]').check();
      await page.locator('.world-admission button[type="submit"]').click();
      await expect(page.locator('[data-world-status="shared"]')).toBeVisible();
      // The quarter speaks the learner's Italian: the painter goes by his Italian name.
      const name = ITALIAN_QUARTER.residents.find(person => person.role === 'painter')?.name;
      if (!name) throw new Error('The Italian quarter names its painter');
      const talk = en.world.quarter_folk.talk.replace('{{name}}', name);
      const action = en.world.interaction_action.replace('{{activity}}', talk);
      if (interaction === 'keyboard') await revealWorldControls(page);
      const control = page.getByRole('button', { name: action, exact: true });
      await expect(control).toBeVisible();
      if (interaction === 'touch') await control.tap();
      else {
        await control.focus();
        await page.keyboard.press('Enter');
      }
      const panel = page.locator('[data-world-native-panel]');
      // The conversation is prepared with him, and only prepared: nothing is created or spent.
      await expect(panel.getByRole('combobox', { name: LQ.prepare.character })).toHaveValue(
        'resident.painter'
      );
      await expect(panel.getByRole('heading', { level: 1, name: LQ.title })).toBeVisible();
      await page.screenshot({ path: info.outputPath('world-encounter.png') });
      await page.keyboard.press('Escape');
      await expect(panel).toBeHidden();
      if (interaction === 'keyboard') await expect(control).toBeFocused();
      expect(commands).toEqual([]);
    });
  });
}

test('beside a resident while a session of the language is open, it comes first and the next is with them', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}, info) => {
  const user = await authenticate();
  await minimizeCompanion(page);
  const painter = QUARTER_FOLK.find(person => person.id === 'resident.painter');
  if (painter?.post.kind !== 'stand') throw new Error('The painter stands at his easel');
  await installInertWorldAdmission(page, user.id, {
    spawn: { x: painter.post.at.x + 1, y: painter.post.at.y },
  });
  if (!baseURL) throw new Error('The World proof requires the configured local server');
  const notifications = apiNetworkGuard.openIdleNotifications(baseURL);
  // A café conversation in Italian, paused: the language's one open session.
  const attempt = languageAttempt({
    phase: 'paused',
    started_at: new Date().toISOString(),
    card: COFFEE_CARD,
  });
  const endpoint = '**/api/v1/training/attempts/' + attempt.id;
  const controls: string[] = [];
  await mockApi([
    { url: notifications.url, method: 'GET', handler: route => route.continue() },
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, world_enabled: true, language_quarter_enabled: true },
      },
    },
    ...languageStoreRoutes({ learners: [learner()] }),
    workspaceRoute(() => attempt),
    { url: endpoint, handler: route => route.fulfill({ json: attempt }) },
    {
      url: endpoint + '/controls',
      method: 'POST',
      handler: route => {
        const request: TrainingControl = route.request().postDataJSON();
        controls.push(request.action);
        if (request.action === 'stop') attempt.phase = 'review';
        attempt.revision++;
        return route.fulfill({ json: receipt(attempt, request.command_id) });
      },
    },
  ]);
  const commands: string[] = [];
  page.on('request', request => {
    if (request.method() === 'POST' && /\/training\/|\/chat\/stream/.test(request.url()))
      commands.push(new URL(request.url()).pathname);
  });
  await page.goto('/en/dashboard/world');
  await page.locator('.world-admission input[type="checkbox"]').check();
  await page.locator('.world-admission button[type="submit"]').click();
  await expect(page.locator('[data-world-status="shared"]')).toBeVisible();
  const name = ITALIAN_QUARTER.residents.find(person => person.role === 'painter')?.name;
  if (!name) throw new Error('The Italian quarter names its painter');
  const talk = en.world.quarter_folk.talk.replace('{{name}}', name);
  await revealWorldControls(page);
  const control = page.getByRole('button', {
    name: en.world.interaction_action.replace('{{activity}}', talk),
    exact: true,
  });
  await control.focus();
  await page.keyboard.press('Enter');

  // The open session comes first, and the painter is said to wait for the next one.
  const panel = page.locator('[data-world-native-panel]');
  const waits = LQ.encounterWaits.replaceAll('{{name}}', name).replace('{{language}}', LQ.names.it);
  await expect(panel.getByRole('status').filter({ hasText: waits })).toBeVisible();
  await expect(panel.getByRole('heading', { name: COFFEE_TITLE })).toBeVisible();
  const fresh = panel.getByRole('button', { name: LQ.newSession });
  await expect(fresh).toBeDisabled();
  await page.screenshot({ path: info.outputPath('world-encounter-waits.png') });

  // Once the conversation is ended, the next session opens on the painter, once.
  await panel.getByRole('button', { name: LQ.controls.stop }).click();
  await expect(fresh).toBeEnabled();
  await fresh.click();
  await expect(panel.getByRole('combobox', { name: LQ.prepare.character })).toHaveValue(
    'resident.painter'
  );
  await expect(panel.getByRole('status').filter({ hasText: waits })).toHaveCount(0);
  await page.screenshot({ path: info.outputPath('world-encounter-next.png') });

  // Ending the conversation is the only command: nothing was prepared, asked or spent.
  expect(controls).toEqual(['stop']);
  expect(commands).toEqual([`/api/v1/training/attempts/${attempt.id}/controls`]);
});
