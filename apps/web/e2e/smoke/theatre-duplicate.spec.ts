/**
 * A finished rehearsal run again: from its review or from the history, a NEW
 * exercise opens with the same settings, every one editable before it starts,
 * and the language of the exchange travels with the preparation.
 * Hermetic HTTP: no model, no provider.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { theatreAttempt, theatreWorkspace } from '../fixtures/training';
import type { TrainingCreate, TrainingReceipt } from '../../src/types/training';

const DUPLICATE = '00000000-0000-4000-8000-0000000000b2';

test('a finished rehearsal is duplicated from its review and from the history as a new, editable exercise', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate();
  const finished = theatreAttempt({
    phase: 'review',
    preparation: {
      ...theatreAttempt().preparation,
      resistance: 'firm',
      opener: 'actor',
      exchange_language: 'en',
    },
  });
  const created = theatreAttempt({ id: DUPLICATE, phase: 'preparing', started_at: null });
  const state = theatreWorkspace(finished);
  const creations: TrainingCreate[] = [];
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: state }),
    },
    { url: `**/api/v1/training/attempts/${finished.id}`, json: finished },
    {
      url: '**/api/v1/training/theatre/grants',
      json: { resource_id: DUPLICATE, grant: 'creation-proof', expires_at: created.expires_at },
    },
    {
      url: '**/api/v1/training/theatre/attempts',
      method: 'POST',
      handler: route => {
        const body: TrainingCreate = route.request().postDataJSON();
        creations.push(body);
        created.preparation = body.preparation;
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: DUPLICATE,
            revision: 1,
            replayed: false,
            execution_id: null,
            checkpoint_id: null,
          } satisfies TrainingReceipt,
        });
      },
    },
    {
      url: `**/api/v1/training/attempts/${DUPLICATE}`,
      handler: route => route.fulfill({ json: created }),
    },
  ]);
  await page.goto('/en/dashboard/theatre');

  // What was prepared says the language of the exchange, under its own name.
  await expect(
    page.getByRole('term').filter({ hasText: 'Language of the exchange' })
  ).toBeVisible();
  await expect(page.getByRole('definition').filter({ hasText: 'English' })).toBeVisible();

  // From the review: the same settings, in a form nothing locks.
  await page.getByRole('button', { name: 'Duplicate this exercise', exact: true }).click();
  const title = page.getByLabel('Exercise title', { exact: true });
  await expect(title).toHaveValue('Protect Friday');
  await expect(page.getByLabel('What would you like to practise?', { exact: true })).toHaveValue(
    'Decline an extra assignment'
  );
  await expect(page.getByLabel("The other person's resistance", { exact: true })).toHaveValue(
    'firm'
  );
  await expect(page.getByLabel('Who starts?', { exact: true })).toHaveValue('actor');
  const situation = page.getByLabel('Situation', { exact: true });
  await expect(situation).toBeEnabled();
  const language = page.getByLabel('Language of the exchange', { exact: true });
  await expect(language).toHaveValue('en');
  await expect(language).toBeEnabled();
  await expect(language).toHaveAccessibleDescription(
    'The other person speaks or writes in this language. The coach’s feedback stays in the application’s language.'
  );
  await expect(language.getByRole('option')).toHaveText([
    'The application’s language',
    'Français',
    'English',
    'Español',
    'Deutsch',
    'Italiano',
    '简体中文',
  ]);
  const results = await new AxeBuilder({ page }).include('main').analyze();
  expect(results.violations).toEqual([]);

  // Modified just before launching: a new title, another language.
  await title.fill('Protect Friday, second try');
  await language.selectOption('es');
  expect(creations).toEqual([]);
  await page.getByRole('button', { name: 'Prepare', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Start rehearsal', exact: true })).toBeVisible();
  expect(creations).toHaveLength(1);
  // A NEW exercise: no passage resumed, no retained goal continued.
  expect(creations[0].checkpoint_id).toBeNull();
  expect(creations[0].saved_goal ?? null).toBeNull();
  expect(creations[0].modality).toBe('written');
  expect(creations[0].preparation).toMatchObject({
    title: 'Protect Friday, second try',
    goal: 'Decline an extra assignment',
    resistance: 'firm',
    opener: 'actor',
    exchange_language: 'es',
  });

  // From the history: the finished rehearsal is read, then copied.
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('button', { name: 'Duplicate Protect Friday', exact: true }).click();
  await expect(page.getByLabel('Exercise title', { exact: true })).toHaveValue('Protect Friday');
  await expect(page.getByLabel('Language of the exchange', { exact: true })).toHaveValue('en');
  await expect(page.getByRole('heading', { level: 1, name: 'Theatre', exact: true })).toBeFocused();
  expect(creations).toHaveLength(1);
});

test('the language of the exchange follows the application by default and is sent as none', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate();
  const created = theatreAttempt({ id: DUPLICATE, phase: 'preparing', started_at: null });
  const creations: TrainingCreate[] = [];
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: theatreWorkspace() }),
    },
    {
      url: '**/api/v1/training/theatre/grants',
      json: { resource_id: DUPLICATE, grant: 'creation-proof', expires_at: created.expires_at },
    },
    {
      url: '**/api/v1/training/theatre/attempts',
      method: 'POST',
      handler: route => {
        const body: TrainingCreate = route.request().postDataJSON();
        creations.push(body);
        created.preparation = body.preparation;
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: DUPLICATE,
            revision: 1,
            replayed: false,
            execution_id: null,
            checkpoint_id: null,
          } satisfies TrainingReceipt,
        });
      },
    },
    {
      url: `**/api/v1/training/attempts/${DUPLICATE}`,
      handler: route => route.fulfill({ json: created }),
    },
  ]);
  await page.goto('/fr/dashboard/theatre');
  // With no rehearsal opened the page opens on a new exercise.
  const language = page.getByLabel('Langue des échanges', { exact: true });
  await expect(language).toHaveValue('');
  await expect(language.getByRole('option').first()).toHaveText('La langue de l’application');
  await page.getByLabel('Titre de l’exercice', { exact: true }).fill('Refuser une réunion');
  await page.getByLabel('Que souhaites-tu travailler ?', { exact: true }).fill('Dire non');
  await page.getByRole('button', { name: 'Préparer', exact: true }).click();
  await expect.poll(() => creations.length).toBe(1);
  expect(creations[0].preparation.exchange_language).toBeNull();
  // Nothing says a language when none was chosen.
  await expect(page.getByRole('term').filter({ hasText: 'Langue des échanges' })).toHaveCount(0);
});
