/** Review reading order, exact quotations, keyboard disclosures and persistent private notes. */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';
import { test, expect, idleNotificationStream } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { theatreWorkspace } from '../fixtures/training';
import {
  EARLIER_GOAL,
  REVIEW_ALTERNATIVE,
  REVIEW_GOAL,
  REVIEW_OVERALL,
  REVIEW_QUOTE,
  reviewAttempt,
} from '../fixtures/theatre-review';
import type { TrainingNotesRequest, TrainingReceipt } from '../../src/types/training';

/** A tall capture keeps the fixed application dock outside the report, without hiding UI. */
async function captureReport(page: Page, report: Locator, name: string): Promise<void> {
  const viewport = page.viewportSize();
  if (!viewport) throw new Error('The review proof requires a controlled viewport.');
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  try {
    await page.setViewportSize({ width: viewport.width, height });
    await page.evaluate(() => window.scrollTo(0, 0));
    await report.screenshot({ path: test.info().outputPath(name) });
  } finally {
    await page.setViewportSize(viewport);
  }
}

test('the latest review separates proposed words and evidence while notes survive reading older feedback', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate({ language: 'fr' });
  const current = reviewAttempt();
  const workspace = theatreWorkspace(current);
  const writes: TrainingNotesRequest[] = [];
  let modelRequests = 0;
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/runs')) modelRequests++;
  });
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: workspace },
    {
      url: `**/api/v1/training/attempts/${current.id}`,
      handler: route => route.fulfill({ json: current }),
    },
    { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
    {
      url: `**/api/v1/training/attempts/${current.id}/notes`,
      method: 'PATCH',
      handler: route => {
        const request: TrainingNotesRequest = route.request().postDataJSON();
        writes.push(request);
        current.notes = request.notes;
        current.revision += 1;
        return route.fulfill({
          json: {
            command_id: request.command_id,
            revision: current.revision,
            resource_id: current.id,
            replayed: false,
            execution_id: null,
            checkpoint_id: null,
          } satisfies TrainingReceipt,
        });
      },
    },
  ]);
  await page.goto('/fr/dashboard/theatre');
  const heading = page.getByRole('heading', { name: 'Bilan écrit', exact: true });
  await expect(heading).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: test.info().outputPath('review-desktop.png'), fullPage: true });

  const latest = page.getByRole('region', { name: 'Dernier bilan', exact: true });
  await expect(latest.getByRole('region', { name: 'Bilan global', exact: true })).toContainText(
    REVIEW_OVERALL
  );
  await expect(latest.getByRole('region', { name: 'Formulation proposée' })).toHaveText(
    /Je vois que cette demande/
  );
  await expect(latest.getByText(REVIEW_ALTERNATIVE, { exact: true })).toBeVisible();
  await expect(latest.getByText(REVIEW_GOAL, { exact: true })).toBeVisible();
  await expect(latest.getByText(REVIEW_QUOTE, { exact: true })).toBeVisible();
  await expect(latest.getByText('Tes mots', { exact: true })).toHaveCount(4);
  await expect(latest.getByText('Commentaire de LIA', { exact: true })).toHaveCount(4);
  await expect(page.getByText(EARLIER_GOAL, { exact: true })).toHaveCount(0);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await captureReport(page, latest, 'review-report-desktop.png');

  const notes = page.getByLabel('Mes notes', { exact: true });
  await notes.fill('Laisser une pause après ma limite.');
  const previous = page.locator('summary').filter({ hasText: 'Bilans précédents' });
  await previous.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText(EARLIER_GOAL, { exact: true })).toBeVisible();
  await expect(
    page
      .getByRole('region', { name: 'Bilan précédent', exact: true })
      .getByRole('region', { name: 'Bilan global', exact: true })
  ).toHaveCount(0);
  await previous.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText(EARLIER_GOAL, { exact: true })).toHaveCount(0);
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('tab', { name: 'Répéter', exact: true }).click();
  await expect(notes).toHaveValue('Laisser une pause après ma limite.');
  expect(writes).toHaveLength(0);
  expect(modelRequests).toBe(0);
  await page.getByRole('button', { name: 'Enregistrer les notes', exact: true }).click();
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0]?.notes).toBe('Laisser une pause après ma limite.');
  await expect(notes).toHaveValue('Laisser une pause après ma limite.');

  await page.setViewportSize({ width: 320, height: 900 });
  await page.evaluate(() => {
    document.documentElement.classList.add('dark');
    window.scrollTo(0, 0);
  });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('review-mobile-dark.png'), fullPage: true });
  await captureReport(page, latest, 'review-report-mobile-dark.png');
  const dialogue = page.locator('summary').filter({ hasText: 'Relire l’échange' });
  await dialogue.focus();
  await page.keyboard.press('Enter');
  await expect(
    page.getByRole('heading', { name: 'Dialogue de répétition', exact: true })
  ).toBeVisible();
  expect(modelRequests).toBe(0);
});

test('an unavailable feedback offer leaves an honest empty review and usable personal notes', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const current = reviewAttempt({ feedback: [], evidence: [] });
  const workspace = theatreWorkspace(current);
  workspace.feedback.available = false;
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: workspace },
    { url: `**/api/v1/training/attempts/${current.id}`, json: current },
    { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
  ]);
  await page.goto('/fr/dashboard/theatre');
  await expect(page.getByRole('button', { name: 'Demander le bilan', exact: true })).toBeDisabled();
  await expect(page.getByRole('region', { name: 'Dernier bilan', exact: true })).toHaveCount(0);
  const notes = page.getByLabel('Mes notes', { exact: true });
  await notes.fill('Une réflexion personnelle sans modèle.');
  await expect(notes).toHaveValue('Une réflexion personnelle sans modèle.');
});
