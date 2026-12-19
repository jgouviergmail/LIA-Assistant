/**
 * Owner request, 24 Nov 2026: a prepared session goes back to its preparation, and a session of
 * the history is prepared again from its settings, without typing anything again. The scene is a
 * long pasted text, as a learner sets a conversation with a letter or a list of words. HTTP alone
 * is replaced; every screen is looked at in three themes and two sizes.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { COFFEE_CARD, languageAttempt, languageStoreRoutes, learner } from '../fixtures/language';
import { look, receipt, unmockedCalls, workspaceRoute } from '../fixtures/language-journey';
import en from '../../locales/en/translation.json';
import type { ImmersionProfile, LanguageLearner } from '../../src/types/language';
import type { TrainingAttempt, TrainingCreate, TrainingEdit } from '../../src/types/training';
import { suiteIso } from '../fixtures/clock';

const LQ = en.languageQuarter;
const SCENE = 'My landlord wrote to me about the flat, and I paste his letter here. '.repeat(48);
const CUSTOM = { setting: SCENE.trim(), objective: 'Answer the landlord politely' };

function ownSession(id: string, overrides: Partial<ImmersionProfile> = {}): TrainingAttempt {
  const base = languageAttempt({ id });
  const profile = base.preparation.immersion;
  if (!profile) throw new Error('A language session has a profile');
  return {
    ...base,
    preparation: {
      ...base.preparation,
      title: CUSTOM.objective,
      goal: CUSTOM.setting.slice(0, 1000),
      immersion: {
        ...profile,
        activity: 'custom',
        situation: null,
        custom: CUSTOM,
        ...overrides,
      },
    },
  };
}

test('a prepared session goes back to its preparation, and the history prepares it again', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  test.setTimeout(300_000);
  await authenticate();
  await minimizeCompanion(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  const leaks = unmockedCalls(page);
  const people = { learners: [learner()] as LanguageLearner[] };
  // A session prepared with its card already written, its scene a long pasted letter.
  const sessions = new Map<string, TrainingAttempt>([
    ['first', { ...ownSession('first'), card: COFFEE_CARD }],
  ]);
  let latest = 'first';
  const edits: TrainingEdit[] = [];
  const created: TrainingCreate[] = [];
  const runs: string[] = [];
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().endsWith('/runs')) runs.push(request.url());
  });
  await mockApi([
    idleNotificationStream,
    ...languageStoreRoutes(people),
    workspaceRoute(() => sessions.get(latest) ?? null),
    {
      url: /\/api\/v1\/training\/attempts\/[^/]+\/preparation$/,
      method: 'PATCH',
      handler: route => {
        const request: TrainingEdit = route.request().postDataJSON();
        edits.push(request);
        const current = sessions.get('first');
        if (!current) return route.fulfill({ status: 404 });
        // The level the card was written for changed: the server asks for a new card.
        sessions.set('first', {
          ...current,
          preparation: request.preparation,
          modality: request.modality ?? current.modality,
          revision: current.revision + 1,
          card: null,
        });
        return route.fulfill({ json: receipt(sessions.get('first')!, request.command_id) });
      },
    },
    {
      url: '**/api/v1/training/language/grants',
      method: 'POST',
      json: {
        resource_id: 'copy',
        grant: 'fixture',
        expires_at: suiteIso(60000),
      },
    },
    {
      url: '**/api/v1/training/language/attempts',
      method: 'POST',
      handler: route => {
        const request: TrainingCreate = route.request().postDataJSON();
        created.push(request);
        sessions.set('copy', {
          ...languageAttempt({ id: 'copy' }),
          preparation: request.preparation,
        });
        latest = 'copy';
        return route.fulfill({ json: receipt(sessions.get('copy')!, request.command_id) });
      },
    },
    {
      url: /\/api\/v1\/training\/attempts\/[^/?]+$/,
      method: 'GET',
      handler: route => {
        const id = new URL(route.request().url()).pathname.split('/').pop() ?? '';
        const session = sessions.get(id);
        return session ? route.fulfill({ json: session }) : route.fulfill({ status: 404 });
      },
    },
  ]);

  await page.goto('/en/dashboard/language');
  const area = page.getByRole('region', { name: LQ.title });

  // The session, opened from the history, waits on its card: its long scene folds to three lines.
  await area.getByRole('tab', { name: LQ.tabs.history }).click();
  await area.getByRole('button', { name: LQ.words.open }).first().click();
  const edit = area.getByRole('button', { name: en.theatre.edit });
  await expect(edit).toBeVisible();
  await expect(area.getByRole('button', { name: en.common.show_more })).toBeVisible();
  await look(page, testInfo, 'session-prepared');

  // Back to its preparation: every setting and the whole pasted scene, nothing typed again.
  await edit.click();
  await expect(
    area.getByRole('status').filter({ hasText: LQ.prepare.editingPrepared })
  ).toBeVisible();
  const scene = area.getByRole('textbox', { name: LQ.prepare.setting });
  await expect(scene).toHaveValue(CUSTOM.setting);
  await expect(area.getByText(/\/ 4,000 characters/)).toBeVisible();
  await area.getByRole('combobox', { name: LQ.prepare.level }).selectOption('B1');
  await look(page, testInfo, 'edit-preparation');
  await area.getByRole('button', { name: LQ.prepare.save }).click();

  // Saved in place: a new card is asked for, nothing was paid meanwhile.
  await expect(area.getByRole('button', { name: LQ.prepare.card })).toBeVisible();
  expect(edits).toHaveLength(1);
  expect(edits[0].modality).toBe('written');
  expect(edits[0].preparation.immersion).toEqual(
    expect.objectContaining({ level: 'B1', activity: 'custom', custom: CUSTOM })
  );

  // The history prepares it again: its settings open a new preparation, changed or not.
  await area.getByRole('tab', { name: LQ.tabs.history }).click();
  await area
    .getByRole('button', { name: LQ.words.againNamed.replace('{{title}}', CUSTOM.objective) })
    .click();
  await expect(area.getByRole('status').filter({ hasText: LQ.prepare.copied })).toBeVisible();
  await expect(area.getByRole('textbox', { name: LQ.prepare.setting })).toHaveValue(CUSTOM.setting);
  await look(page, testInfo, 'prepare-again');
  await area.getByRole('button', { name: LQ.prepare.create }).click();
  await expect(area.getByRole('button', { name: LQ.prepare.card })).toBeVisible();
  expect(created).toHaveLength(1);
  expect(created[0].preparation.immersion).toEqual(
    expect.objectContaining({ level: 'B1', activity: 'custom', custom: CUSTOM })
  );

  expect(runs).toEqual([]);
  expect(leaks).toEqual([]);
});
