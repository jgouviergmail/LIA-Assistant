/**
 * Kept until its owner deletes it (owner rule 2026-11-18): a rehearsal states no
 * deadline, and the history deletes a selection in ONE confirmed act whose answer
 * says what was deleted and why the rest was not (ADR-259).
 * Hermetic HTTP: no model, no provider.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { theatreAttempt, theatreWorkspace } from '../fixtures/training';
import type { TrainingBulkErase, TrainingWorkspace } from '../../src/types/training';
import type { BulkErasure } from '../../src/types/private-bulk';
import { expectOneLeftEdge, expectTitleRuled } from '../fixtures/row-edges';
import { suiteIso } from '../fixtures/clock';

const KEPT = '00000000-0000-4000-8000-0000000000d1';
const CLOSED = '00000000-0000-4000-8000-0000000000d2';
const SAVED = '00000000-0000-4000-8000-0000000000d5';

function history(): TrainingWorkspace {
  const rehearsal = theatreAttempt({ id: KEPT, phase: 'review', revision: 6, expires_at: null });
  const closed = theatreAttempt({
    id: CLOSED,
    phase: 'closed',
    revision: 3,
    expires_at: null,
    created_at: suiteIso(-86400000),
    preparation: { ...theatreAttempt().preparation, title: 'Ask for a raise' },
  });
  const state = theatreWorkspace();
  state.history = [
    {
      ...rehearsal,
      title: 'Protect Friday',
      kind: 'attempt',
      saved_outcome_id: null,
      saved_revision: null,
    },
    {
      ...closed,
      title: 'Ask for a raise',
      kind: 'attempt',
      saved_outcome_id: null,
      saved_revision: null,
    },
    {
      ...closed,
      id: '00000000-0000-4000-8000-0000000000d9',
      title: 'Say no kindly',
      kind: 'saved',
      saved_outcome_id: SAVED,
      saved_revision: 2,
      expires_at: null,
    },
  ];
  state.history_total = 3;
  state.bounds.retention_seconds = 0;
  return state;
}

test('kept rehearsals state no deadline and a selection is deleted in one confirmed act', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate();
  const state = history();
  const batches: TrainingBulkErase[] = [];
  const kept = theatreAttempt({ id: KEPT, phase: 'review', revision: 6, expires_at: null });
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: state }),
    },
    { url: `**/api/v1/training/attempts/${KEPT}`, json: kept },
    { url: `**/api/v1/training/attempts/${KEPT}/saved-outcome`, json: null },
    {
      url: '**/api/v1/training/bulk-delete',
      method: 'POST',
      handler: route => {
        const body: TrainingBulkErase = route.request().postDataJSON();
        batches.push(body);
        // The saved selection was already deleted on another device.
        state.history = state.history.filter(entry => entry.id !== KEPT && entry.kind !== 'saved');
        state.history_total = 1;
        return route.fulfill({
          json: {
            deleted: [KEPT],
            skipped: [{ id: SAVED, code: 'not_found' }],
          } satisfies BulkErasure,
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/theatre');
  await page.getByRole('tab', { name: 'History', exact: true }).click();

  // A kept rehearsal opened from the history states no deadline.
  await page.getByRole('button', { name: 'Open repetition', exact: true }).first().click();
  await expect(page.getByRole('heading', { name: 'Protect Friday' }).first()).toBeVisible();
  await expect(page.getByText(/available until/i)).toHaveCount(0);
  await page.getByRole('tab', { name: 'History', exact: true }).click();

  const kept_ = page.getByRole('checkbox', { name: 'Select “Protect Friday”', exact: true });
  const saved = page.getByRole('checkbox', { name: 'Select “Say no kindly”', exact: true });
  await kept_.click();
  await saved.focus();
  await page.keyboard.press('Space');
  const bar = page.getByRole('region', { name: 'Selected entries', exact: true });
  await expect(bar).toContainText('2 entries selected');
  const results = await new AxeBuilder({ page }).include('main').analyze();
  expect(results.violations).toEqual([]);

  await bar.getByRole('button', { name: 'Delete the selection', exact: true }).click();
  const confirm = page.getByRole('alertdialog', { name: 'Delete these 2 entries?', exact: true });
  await expect(confirm).toContainText('Each rehearsal goes with the retries built on it.');
  await confirm.getByRole('button', { name: 'Delete the selection', exact: true }).click();

  await expect.poll(() => batches.length).toBe(1);
  // A rehearsal at the revision seen; a saved selection by its own id and revision.
  expect(batches[0].items).toEqual([
    { kind: 'attempt', id: KEPT, revision: 6 },
    { kind: 'saved', id: SAVED, revision: 2 },
  ]);
  await expect(page.getByText('1 entry deleted.', { exact: true })).toBeVisible();
  await expect(
    page.getByText('1 entry was not deleted: already deleted.', { exact: true })
  ).toBeVisible();
  await expect(bar).toHaveCount(0);
  await expect(page.getByRole('heading', { level: 2, name: 'History', exact: true })).toBeFocused();
  await expect(
    page.getByRole('checkbox', { name: 'Select “Ask for a raise”', exact: true })
  ).toBeVisible();
});

for (const width of [1440, 390]) {
  test(`a history row reads on one left edge, its actions on the right (${width} px)`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await minimizeCompanion(page);
    await authenticate();
    const state = history();
    await mockApi([
      idleNotificationStream,
      {
        url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
        handler: route => route.fulfill({ json: state }),
      },
    ]);
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/en/dashboard/theatre');
    await page.getByRole('tab', { name: 'History', exact: true }).click();
    // The title, its date and state, and its consumption: one edge, rehearsal or saved selection.
    await expectOneLeftEdge(page, 'Select “Protect Friday”');
    await expectOneLeftEdge(page, 'Select “Say no kindly”');
    // A rule closes each title's band.
    await expectTitleRuled(page, 'Select “Protect Friday”');
    await expectTitleRuled(page, 'Select “Say no kindly”');
  });
}
