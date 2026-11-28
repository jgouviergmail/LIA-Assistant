/** Explicitly selected overall assessment, private editable retention and native mail preview. */
import { test, expect, idleNotificationStream } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { theatreWorkspace } from '../fixtures/training';
import { reviewAttempt, REVIEW_OVERALL } from '../fixtures/theatre-review';
import type {
  TrainingReceipt,
  TrainingSavedOutcome,
  TrainingSaveSelection,
} from '../../src/types/training';

test('only the selected and edited global assessment is retained', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate({ language: 'fr' });
  const current = reviewAttempt();
  let saved: TrainingSavedOutcome | null = null;
  const writes: TrainingSaveSelection[] = [];
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: theatreWorkspace(current) },
    { url: `**/api/v1/training/attempts/${current.id}`, json: current },
    {
      url: `**/api/v1/training/attempts/${current.id}/saved-outcome`,
      handler: route => {
        if (route.request().method() === 'GET') return route.fulfill({ json: saved });
        const request: TrainingSaveSelection = route.request().postDataJSON();
        writes.push(request);
        saved = {
          id: 'selected',
          revision: 1,
          exercise_id: current.exercise_id,
          origin_attempt_ref: current.id,
          origin_created_at: current.created_at,
          origin_modality: 'written',
          created_at: current.created_at,
          updated_at: current.created_at,
          usage: current.usage,
          content: {
            title: current.preparation.title,
            observations: [],
            overall_assessment: request.overall_assessment,
            wording: request.wording,
            next_goal: request.next_goal,
            notes: request.notes,
          },
        };
        return route.fulfill({
          json: {
            command_id: request.command_id,
            revision: 1,
            resource_id: saved.id,
            replayed: false,
            execution_id: null,
            checkpoint_id: null,
          } satisfies TrainingReceipt,
        });
      },
    },
  ]);
  await page.goto('/fr/dashboard/theatre');
  await page.getByRole('button', { name: 'Conserver une sélection', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const overall = dialog.getByRole('checkbox', { name: 'Bilan global', exact: true });
  await expect(overall).not.toBeChecked();
  await overall.check();
  const body = dialog.getByRole('textbox', { name: 'Bilan global', exact: true });
  await expect(body).toHaveValue(REVIEW_OVERALL);
  await body.fill('Ma synthèse : annoncer ma limite avant ma disponibilité.');
  await dialog.getByRole('button', { name: 'Conserver ces éléments', exact: true }).click();
  await expect(dialog).not.toBeVisible();
  expect(writes).toHaveLength(1);
  expect(writes[0]).toMatchObject({
    observations: [],
    overall_assessment: 'Ma synthèse : annoncer ma limite avant ma disponibilité.',
    wording: '',
    next_goal: '',
    notes: '',
  });
  await expect(
    page.getByText('Ma synthèse : annoncer ma limite avant ma disponibilité.', { exact: true })
  ).toBeVisible();
});

test('mail preview begins empty and adds only the chosen review sections', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate({ language: 'fr' });
  const current = reviewAttempt({ notes: 'Note personnelle de relecture.' });
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: theatreWorkspace(current) },
    { url: `**/api/v1/training/attempts/${current.id}`, json: current },
    { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
  ]);
  await page.goto('/fr/dashboard/theatre');
  await page.getByRole('button', { name: 'Préparer un e-mail', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const preview = dialog.getByRole('textbox', { name: 'Texte à reprendre', exact: true });
  await expect(preview).toHaveValue('');
  await dialog.getByRole('button', { name: 'Ajouter la formulation' }).click();
  await expect(preview).toHaveValue(current.feedback.at(-1)!.feedback.alternative);
  await dialog.getByRole('button', { name: 'Ajouter le bilan global', exact: true }).click();
  await dialog.getByRole('button', { name: 'Ajouter les observations', exact: true }).click();
  await dialog.getByRole('button', { name: 'Ajouter les notes personnelles', exact: true }).click();
  const selected = await preview.inputValue();
  expect(selected).toContain(REVIEW_OVERALL);
  expect(selected).toContain(current.feedback.at(-1)!.feedback.observations[0].comment);
  expect(selected).toContain(current.notes);
  expect(selected).not.toContain(current.evidence[1].text);
  await preview.fill('Texte revu pour un véritable e-mail.');
  await dialog.getByRole('button', { name: 'Annuler', exact: true }).click();
  await page.getByRole('button', { name: 'Préparer un e-mail complet', exact: true }).click();
  await expect(preview.locator('h1')).toHaveText('Compte rendu de la répétition');
  await expect(preview).not.toContainText('Texte revu pour un véritable e-mail.');
  await dialog.getByRole('button', { name: 'Annuler', exact: true }).click();
  await page.getByRole('button', { name: 'Préparer un e-mail', exact: true }).click();
  await expect(preview).toHaveValue('Texte revu pour un véritable e-mail.');
});

test('mail from the saved selection includes only kept material after the rehearsal expires', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate({ language: 'fr' });
  const current = reviewAttempt();
  const workspace = theatreWorkspace(current);
  const saved: TrainingSavedOutcome = {
    id: 'saved-review',
    revision: 2,
    exercise_id: current.exercise_id,
    origin_attempt_ref: current.id,
    origin_created_at: current.created_at,
    origin_modality: 'written',
    created_at: current.created_at,
    updated_at: current.created_at,
    usage: current.usage,
    content: {
      title: current.preparation.title,
      observations: [{ criterion: 'clarity', quote: 'Extrait gardé', comment: 'Commentaire relu' }],
      overall_assessment: 'Bilan réécrit pour le garder',
      wording: '',
      next_goal: '',
      notes: 'Ma note conservée',
    },
  };
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      json: {
        ...workspace,
        active_attempt_id: null,
        history: [
          {
            ...workspace.history[0],
            kind: 'saved',
            saved_outcome_id: saved.id,
            saved_revision: saved.revision,
            expires_at: null,
          },
        ],
      },
    },
    { url: `**/api/v1/training/saved-outcomes/${saved.id}`, json: saved },
  ]);
  await page.goto('/fr/dashboard/theatre');
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('button', { name: 'Ouvrir les éléments conservés', exact: true }).click();
  await page.getByRole('button', { name: 'Préparer un e-mail', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const preview = dialog.getByRole('textbox', { name: 'Texte à reprendre', exact: true });
  await expect(preview).toHaveValue('');
  await expect(dialog.getByRole('button', { name: 'Ajouter la formulation' })).toHaveCount(0);
  await expect(dialog.getByRole('button', { name: 'Ajouter l’échange' })).toHaveCount(0);
  await dialog.getByRole('button', { name: 'Ajouter le bilan global', exact: true }).click();
  await expect(preview).toHaveValue('Bilan global\nBilan réécrit pour le garder');
  await preview.clear();
  await dialog.getByRole('button', { name: 'Ajouter tous les éléments conservés' }).click();
  const report = await preview.inputValue();
  for (const text of [
    saved.content.overall_assessment,
    'Extrait gardé',
    'Commentaire relu',
    saved.content.notes,
  ]) {
    expect(report).toContain(text);
  }
  expect(report).not.toContain(current.evidence[1].text);
  expect(report).not.toContain(REVIEW_OVERALL);
});

test('a report above the published mail limit is editable and never silently cut', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate({ language: 'fr' });
  const current = reviewAttempt();
  const workspace = theatreWorkspace(current);
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      json: { ...workspace, bounds: { ...workspace.bounds, mail_body_chars: 180 } },
    },
    { url: `**/api/v1/training/attempts/${current.id}`, json: current },
    { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
  ]);
  await page.goto('/fr/dashboard/theatre');
  await page.getByRole('button', { name: 'Préparer un e-mail complet', exact: true }).click();
  const dialog = page.getByRole('dialog');
  const preview = dialog.getByRole('textbox', { name: 'Texte à reprendre', exact: true });
  expect((await preview.innerText()).length).toBeGreaterThan(180);
  const next = dialog.getByRole('button', { name: 'Ouvrir la composition', exact: true });
  await expect(next).toBeDisabled();
  await expect(dialog.getByRole('alert')).toContainText('180 caractères');
  await preview.fill('Un compte rendu que je souhaite reprendre.');
  await expect(next).toBeEnabled();
  await expect(dialog.getByRole('alert')).toHaveCount(0);
});

test('personal Live consumption survives a new visit and stays separate from platform costs', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await minimizeCompanion(page);
  await authenticate({ language: 'fr' });
  const current = reviewAttempt({ modality: 'live' });
  current.usage.personal_live = [
    {
      session_id: 'first',
      provider: 'gemini',
      tokens: 380,
      cost_eur: '0.000846',
      seconds: 35,
      finalized: true,
    },
    {
      session_id: 'second',
      provider: 'elevenlabs',
      tokens: null,
      cost_eur: '0.108',
      seconds: 25,
      finalized: true,
    },
  ];
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      json: { ...theatreWorkspace(current), active_attempt_id: null },
    },
    { url: `**/api/v1/training/attempts/${current.id}`, json: current },
    { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
  ]);
  await page.goto('/fr/dashboard/theatre');
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  const usage = page.getByTestId('training-live-usage');
  await expect(usage).toContainText('0,108846');
  await expect(usage).toContainText('ta clé API');
  await page.reload();
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await expect(usage).toContainText('0,108846');
  await expect(usage).toContainText('1:00');
  await page.screenshot({ path: testInfo.outputPath('history-desktop.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(usage).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true
  );
  await page.screenshot({ path: testInfo.outputPath('history-mobile.png') });
});
