/**
 * Kept until its owner deletes it (owner rule 2026-11-18): a Focus session states
 * no deadline, and the history deletes a selection in ONE confirmed act whose
 * answer says what was deleted and why the rest was not (ADR-259).
 * Hermetic HTTP: no model, no provider.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import type {
  FocusBulkErase,
  FocusInterval,
  FocusOutcome,
  FocusWorkspace,
} from '../../src/types/focus';
import type { BulkErasure } from '../../src/types/private-bulk';
import {
  expectOneLeftEdge,
  expectTermsOnTheirValuesBaseline,
  expectTitleRuled,
} from '../fixtures/row-edges';
import { suiteNow } from '../fixtures/clock';

const FIRST = '00000000-0000-4000-8000-0000000000c1';
const SECOND = '00000000-0000-4000-8000-0000000000c2';
const RECAP = '00000000-0000-4000-8000-0000000000c5';

function kept(id: string, title: string, now: number, hoursAgo: number): FocusInterval {
  const start = now - hoursAgo * 3600000;
  return {
    duration: { elapsed_seconds: 1500, planned_seconds: 1500 },
    created_at: new Date(start).toISOString(),
    saved: false,
    session: { id, title },
    id,
    revision: 4,
    phase: 'ended',
    reason: 'deadline',
    duration_seconds: 1500,
    started_at: new Date(start).toISOString(),
    deadline_at: new Date(start + 1500000).toISOString(),
    paused_at: null,
    ended_at: new Date(start + 1500000).toISOString(),
    // Kept until its owner deletes it: no deadline is published.
    expires_at: null,
    ticket_id: null,
    content: { intention: title, recap: '', next_step: '', self_report: 'unset' },
  };
}

function recapAlone(now: number): FocusOutcome {
  return {
    duration: { elapsed_seconds: 1200, planned_seconds: 1500 },
    session: { id: RECAP, title: 'Plan the week' },
    interval_id: null,
    id: RECAP,
    revision: 1,
    created_at: new Date(now - 30 * 3600000).toISOString(),
    content: { intention: 'Plan the week', recap: 'Done.', next_step: '', self_report: 'unset' },
    ticket_id: null,
    coach: null,
  };
}

function workspace(now: number): FocusWorkspace {
  return {
    server_now: new Date(now).toISOString(),
    can_create: true,
    can_coach: false,
    current: null,
    history_total: 3,
    history_offset: 0,
    history_limit: 20,
    intervals: [
      kept(FIRST, 'Write the introduction', now, 2),
      kept(SECOND, 'Review the figures', now, 5),
    ],
    outcomes: [recapAlone(now)],
    attempts: [],
    bounds: {
      duration_min: 300,
      duration_max: 5400,
      duration_default: 1500,
      coach_input_chars: 4000,
      coach_wait_seconds: 80,
      resume_seconds: 0,
      intention_chars: 500,
      note_chars: 1000,
      saved_max: 200,
      poll_seconds: 15,
    },
  };
}

test('kept sessions state no deadline and a selection is deleted in one confirmed act', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const now = suiteNow();
  const state = workspace(now);
  const batches: FocusBulkErase[] = [];
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/bulk-delete',
      method: 'POST',
      handler: route => {
        const body: FocusBulkErase = route.request().postDataJSON();
        batches.push(body);
        // The second session changed on another device: the server refuses it alone.
        state.intervals = state.intervals.filter(row => row.id !== FIRST);
        state.outcomes = [];
        state.history_total = 1;
        return route.fulfill({
          json: {
            deleted: [FIRST, RECAP],
            skipped: [{ id: SECOND, code: 'focus_revision_conflict' }],
          } satisfies BulkErasure,
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');

  // The page opens on a preparation, which says the words are kept until
  // deleted, never « expire in 0 hours ».
  await expect(
    page.getByText(
      'Your words stay private and are kept until you delete them. LIA only knows how many sessions you did this week, for how long, and their titles.',
      { exact: true }
    )
  ).toBeVisible();
  await expect(page.getByText(/expire/i)).toHaveCount(0);
  // A blank preparation has nothing to cancel.
  await expect(page.getByRole('button', { name: 'Cancel preparation', exact: true })).toHaveCount(
    0
  );

  await page.getByRole('tab', { name: 'History', exact: true }).click();
  const first = page.getByRole('checkbox', {
    name: 'Select “Write the introduction”',
    exact: true,
  });
  const second = page.getByRole('checkbox', { name: 'Select “Review the figures”', exact: true });
  await first.click();
  const bar = page.getByRole('region', { name: 'Selected entries', exact: true });
  await expect(bar).toContainText('1 entry selected');
  await bar.getByRole('checkbox', { name: 'Select every entry on this page', exact: true }).click();
  await expect(bar).toContainText('3 entries selected');

  // The keyboard reaches and toggles a row as the pointer does.
  await second.focus();
  await page.keyboard.press('Space');
  await expect(second).not.toBeChecked();
  await expect(bar).toContainText('2 entries selected');
  await page.keyboard.press('Space');
  await expect(bar).toContainText('3 entries selected');
  const results = await new AxeBuilder({ page }).include('main').analyze();
  expect(results.violations).toEqual([]);

  await bar.getByRole('button', { name: 'Delete the selection', exact: true }).click();
  const confirm = page.getByRole('alertdialog', { name: 'Delete these 3 entries?', exact: true });
  await expect(confirm).toContainText('These entries and their recaps will be deleted.');
  expect(batches).toEqual([]);
  await confirm.getByRole('button', { name: 'Delete the selection', exact: true }).click();

  await expect.poll(() => batches.length).toBe(1);
  // One batch: each session at the revision seen, the recap alone by its id.
  expect(batches[0].items).toHaveLength(3);
  expect(batches[0].items).toEqual(
    expect.arrayContaining([
      { kind: 'interval', id: FIRST, revision: 4 },
      { kind: 'interval', id: SECOND, revision: 4 },
      { kind: 'outcome', id: RECAP },
    ])
  );
  // Both halves of the answer are said.
  await expect(page.getByText('2 entries deleted.', { exact: true })).toBeVisible();
  await expect(
    page.getByText('1 entry was not deleted: changed in the meantime.', { exact: true })
  ).toBeVisible();
  await expect(bar).toHaveCount(0);
  await expect(page.getByRole('heading', { level: 2, name: 'History', exact: true })).toBeFocused();
  await expect(second).toBeVisible();
  await expect(first).toHaveCount(0);
});

test('cancelling the confirmation deletes nothing and keeps the selection', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace(suiteNow());
  const batches: unknown[] = [];
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/bulk-delete',
      method: 'POST',
      handler: route => {
        batches.push(route.request().postDataJSON());
        return route.fulfill({ json: { deleted: [], skipped: [] } satisfies BulkErasure });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page
    .getByRole('checkbox', { name: 'Select “Write the introduction”', exact: true })
    .click();
  const bar = page.getByRole('region', { name: 'Selected entries', exact: true });
  await bar.getByRole('button', { name: 'Delete the selection', exact: true }).click();
  const confirm = page.getByRole('alertdialog', { name: 'Delete this entry?', exact: true });
  await confirm.getByRole('button', { name: 'Cancel', exact: true }).click();
  await expect(confirm).toHaveCount(0);
  await expect(bar).toContainText('1 entry selected');
  expect(batches).toEqual([]);
});

for (const width of [1440, 390]) {
  test(`a history row reads on one left edge, its actions on the right (${width} px)`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    const state = workspace(suiteNow());
    state.intervals[0].content = {
      intention: 'Write the introduction',
      recap: '',
      next_step: 'Draft the first section of the document',
      self_report: 'progress',
    };
    await mockApi([
      idleNotificationStream,
      { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
      { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    ]);
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/en/dashboard/focus');
    await page.getByRole('tab', { name: 'History', exact: true }).click();
    // The title, its time and badges, the measured time and the next step: one edge.
    await expectOneLeftEdge(page, 'Select “Write the introduction”');
    // A kept recap alone reads the same way.
    await expectOneLeftEdge(page, 'Select “Plan the week”');
    // A rule closes each title's band.
    await expectTitleRuled(page, 'Select “Write the introduction”');
    await expectTitleRuled(page, 'Select “Plan the week”');
    // Each term reads on its value's baseline: the two times, and the next step
    // beside its term on a wide screen (under it on a phone).
    await expectTermsOnTheirValuesBaseline(
      page,
      'Select “Write the introduction”',
      width < 640 ? 2 : 3
    );
    await expectTermsOnTheirValuesBaseline(page, 'Select “Plan the week”', 2);
  });
}

test('the one-edge measure refuses a row whose lines leave the title’s edge', async ({ page }) => {
  const row = (shift: string) => `
    <ul><li style="display:flex;gap:4px;width:600px">
      <label><input type="checkbox" aria-label="Select row ${shift}"></label>
      <div style="flex:1">
        <div style="display:flex;justify-content:space-between">
          <div><h4 style="margin:0">Title</h4><div><span>19:40</span></div></div>
          <div><button type="button">Delete</button></div>
        </div>
        <div style="padding-left:${shift}"><span>Time spent 23 min</span></div>
      </div>
    </li></ul>`;
  await page.setContent(row('0px') + row('38px'));
  await expectOneLeftEdge(page, 'Select row 0px');
  await expect(expectOneLeftEdge(page, 'Select row 38px')).rejects.toThrow();
});

test('the rule and baseline measures refuse an unruled title and a floating term', async ({
  page,
}) => {
  // The defect as it shipped: a flex term whose icon lends it its bottom edge as a
  // baseline, centred items, and no rule under the title.
  const row = (name: string, ruled: boolean, align: string) => `
    <ul><li style="display:flex;gap:4px;width:600px;font:14px/20px sans-serif">
      <label><input type="checkbox" aria-label="${name}"></label>
      <div style="flex:1">
        <div style="display:flex;justify-content:space-between;${
          ruled ? 'border-bottom:1px solid #888;padding-bottom:12px' : ''
        }">
          <div><h4 style="margin:0">Title</h4></div>
          <div><button type="button">Delete</button></div>
        </div>
        <dl style="margin:12px 0 0"><div style="display:flex;align-items:${align};gap:6px">
          <dt style="display:flex;align-items:${align};gap:6px;font-size:12px;line-height:16px">
            <svg width="16" height="16" style="align-self:center"></svg>Next step</dt>
          <dd style="margin:0">Draft the first part</dd>
        </div></dl>
      </div>
    </li></ul>`;
  await page.setContent(
    row('Select fixed', true, 'baseline') + row('Select shipped', false, 'center')
  );
  await expectTitleRuled(page, 'Select fixed');
  await expectTermsOnTheirValuesBaseline(page, 'Select fixed', 1);
  await expect(expectTitleRuled(page, 'Select shipped')).rejects.toThrow();
  await expect(expectTermsOnTheirValuesBaseline(page, 'Select shipped', 1)).rejects.toThrow();
});
