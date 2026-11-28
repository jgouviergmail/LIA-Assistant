/** Written rehearsal in the real app, with hermetic HTTP and no paid provider. */
import AxeBuilder from '@axe-core/playwright';
import {
  test,
  expect,
  idleNotificationStream,
  waitForMockGate,
  expectMultipartFile,
} from '../fixtures';
import { theatreAttempt, theatreWorkspace } from '../fixtures/training';
import { minimizeCompanion } from '../fixtures/companion';
import type {
  TrainingControl,
  TrainingCreate,
  TrainingReceipt,
  TrainingRunRequest,
  TrainingRun,
} from '../../src/types/training';

test('preparation stays free and keeps focused unsaved words across a background refresh', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  await page.setViewportSize({ width: 320, height: 900 });
  await minimizeCompanion(page);
  await authenticate();
  await page.setViewportSize({ width: 1280, height: 900 });
  const state = theatreWorkspace();
  const current = theatreAttempt({ phase: 'preparing', started_at: null });
  const writes: string[] = [];
  const files = [
    { name: 'project-notes.txt', content: 'The project deadline is Friday.' },
    { name: 'working-agreement.txt', content: 'New assignments require a shared estimate.' },
  ];
  let documentsRead = 0;
  page.on('request', request => {
    if (request.method() === 'POST') writes.push(new URL(request.url()).pathname);
  });
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: state }),
    },
    {
      url: '**/api/v1/training/theatre/documents/preview',
      method: 'POST',
      handler: route => {
        const file = files[documentsRead++];
        expectMultipartFile(route.request(), browserName, file);
        return route.fulfill({ json: { name: file.name, text: file.content } });
      },
    },
    {
      url: '**/api/v1/training/theatre/grants',
      json: { resource_id: current.id, grant: 'creation-proof', expires_at: current.expires_at },
    },
    {
      url: '**/api/v1/training/theatre/attempts',
      method: 'POST',
      handler: route => {
        const body: TrainingCreate = route.request().postDataJSON();
        current.preparation = body.preparation;
        expect(body.source).toBeNull();
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: current.id,
            revision: 1,
            replayed: false,
            execution_id: null,
            checkpoint_id: null,
          } satisfies TrainingReceipt,
        });
      },
    },
    {
      url: `**/api/v1/training/attempts/${current.id}`,
      handler: route => route.fulfill({ json: current }),
    },
  ]);
  await page.goto('/en/dashboard/theatre');
  // With no rehearsal opened the page opens on a new exercise.
  const title = page.getByLabel('Exercise title', { exact: true });
  await title.fill('Protect Friday');
  const goal = page.getByLabel('What would you like to practise?', { exact: true });
  await goal.fill('Decline the extra assignment');
  await page.getByLabel('Situation', { exact: true }).selectOption('custom');
  const situation = page.getByLabel('Your situation', { exact: true });
  await situation.fill('I am declining a request from a neighbour.');
  await expect(situation).toHaveAccessibleDescription(
    'Describe your role, your counterpart’s role and what makes this conversation difficult.'
  );
  await page.getByLabel('Who starts?', { exact: true }).selectOption('actor');
  await page.getByLabel("The other person's resistance", { exact: true }).selectOption('hostile');
  await goal.focus();
  const refreshed = page.waitForResponse(response => /\/training\/theatre\?/.test(response.url()));
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await refreshed;
  await expect(goal).toBeFocused();
  await expect(goal).toHaveValue('Decline the extra assignment');
  await expect(title).toHaveValue('Protect Friday');
  expect(writes.filter(path => path.includes('/training/'))).toEqual([]);
  await expect(situation).toHaveValue('I am declining a request from a neighbour.');
  const contextToggle = page.locator('summary').filter({ hasText: 'Context you choose' });
  await contextToggle.focus();
  await page.keyboard.press('Enter');
  const context = page.getByLabel('Facts for this fictional situation (optional)', { exact: true });
  await context.fill('This conversation takes place before the weekly meeting.');
  await page.getByLabel('Exercise documents', { exact: true }).setInputFiles(
    files.map(file => ({
      name: file.name,
      mimeType: 'text/plain',
      buffer: Buffer.from(file.content),
    }))
  );
  const preview = page.locator('summary').filter({ hasText: files[0].name });
  await preview.click();
  await expect(page.getByText(files[0].content, { exact: true })).toBeVisible();
  await contextToggle.click();
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('tab', { name: 'Rehearse', exact: true }).click();
  await expect(goal).toHaveValue('Decline the extra assignment');
  await expect(situation).toHaveValue('I am declining a request from a neighbour.');
  await contextToggle.click();
  await expect(context).toHaveValue('This conversation takes place before the weekly meeting.');
  await expect(preview).toBeVisible();
  await page.getByRole('button', { name: 'Remove working-agreement.txt', exact: true }).click();
  await expect(page.getByLabel('Exercise documents', { exact: true })).toBeFocused();
  await expect(page.locator('summary').filter({ hasText: files[1].name })).toHaveCount(0);
  expect(documentsRead).toBe(2);
  await contextToggle.click();
  const researchToggle = page.locator('summary').filter({ hasText: 'Web research' });
  await researchToggle.click();
  const before = page.getByRole('switch', { name: 'Before starting', exact: true });
  const during = page.getByRole('switch', { name: 'During the rehearsal', exact: true });
  await expect(before).not.toBeChecked();
  await expect(during).not.toBeChecked();
  await before.check();
  await during.check();
  await before.uncheck();
  await expect(during).toBeChecked();
  await during.uncheck();
  await researchToggle.click();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: test.info().outputPath('theatre-preparation-desktop.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 900 });
  await page.evaluate(() => document.documentElement.classList.add('dark'));
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: test.info().outputPath('theatre-preparation-mobile-dark.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.evaluate(() => document.documentElement.classList.remove('dark'));
  await page.getByRole('button', { name: 'Prepare', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Protect Friday', exact: true })).toBeVisible();
  expect(writes.filter(path => path.includes('/training/'))).toEqual([
    '/api/v1/training/theatre/documents/preview',
    '/api/v1/training/theatre/documents/preview',
    '/api/v1/training/theatre/grants',
    '/api/v1/training/theatre/attempts',
  ]);
  expect(current.preparation.documents).toEqual([{ name: files[0].name, text: files[0].content }]);
  expect(writes.filter(path => /chat\/stream|live\/sessions/.test(path))).toEqual([]);
  const accessibility = await new AxeBuilder({ page }).include('main').analyze();
  expect(accessibility.violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('theatre-prepared.png'), fullPage: true });
});

test('research failure keeps the draft and recovery reads without automatically sending it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate();
  const current = theatreAttempt();
  current.preparation.research_during = true;
  const state = theatreWorkspace(current);
  const draft = 'I can help next week after the current delivery.';
  const calls: TrainingRunRequest[] = [];
  let reads = 0;
  let result: TrainingRun = {
    id: 'research-1',
    attempt_id: current.id,
    phase: 'closed',
    outcome: 'failed',
    failure_code: 'training_research_unavailable',
    revoked: false,
    usage_state: 'available',
    cost_eur: '0.001',
    decision_available: true,
  };
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: state }),
    },
    {
      url: `**/api/v1/training/attempts/${current.id}`,
      handler: route => route.fulfill({ json: current }),
    },
    {
      url: `**/api/v1/training/attempts/${current.id}/runs`,
      method: 'POST',
      handler: route => {
        const body: TrainingRunRequest = route.request().postDataJSON();
        expect(body.revision).toBe(current.revision);
        expect(body.text).toBe(draft);
        calls.push(body);
        current.revision += 1;
        if (body.purpose === 'research_during') {
          const recovered = calls.length === 2;
          current.research.push({
            execution_id: `research-${calls.length}`,
            purpose: 'research_during',
            created_at: state.server_now,
            input_digest: 'server-owned',
            draft,
            evidence_count: 0,
            status: recovered ? 'used' : 'unavailable',
            query: recovered ? 'Managing project workload' : null,
            provider: 'searxng',
            sources: recovered
              ? [
                  {
                    title: 'Project guide',
                    url: 'https://example.org/guide',
                    excerpt: 'Agree on capacity before adding a deadline.',
                  },
                ]
              : [],
          });
          if (recovered) {
            result = { ...result, id: 'research-2', outcome: 'answered', failure_code: null };
            return route.abort('failed');
          }
        } else {
          expect(body.purpose).toBe('actor');
          result = { ...result, id: 'actor-1', outcome: 'answered', failure_code: null };
          current.evidence = [
            {
              id: 'person-1',
              sequence: 1,
              speaker: 'person',
              provenance: 'typed',
              text: draft,
              created_at: state.server_now,
            },
          ];
        }
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: current.id,
            revision: current.revision,
            replayed: false,
            execution_id: result.id,
            checkpoint_id: null,
          } satisfies TrainingReceipt,
        });
      },
    },
    {
      url: '**/api/v1/training/commands/*/run',
      handler: route => {
        reads += 1;
        return route.fulfill({ json: result });
      },
    },
  ]);
  await page.goto('/en/dashboard/theatre');
  const reply = page.getByLabel('Your reply', { exact: true });
  await reply.fill(draft);
  await page.getByRole('button', { name: 'Reply', exact: true }).click();
  await expect(page.getByRole('main').getByRole('alert')).toContainText(
    'The search could not be completed.'
  );
  await expect(reply).toHaveValue(draft);
  expect(calls.map(call => call.purpose)).toEqual(['research_during']);
  await page.getByRole('button', { name: 'Reply', exact: true }).click();
  await page.getByRole('button', { name: 'Check request status', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Check request status', exact: true })).toHaveCount(
    0
  );
  await expect(reply).toHaveValue(draft);
  expect(reads).toBe(2);
  expect(calls.map(call => call.purpose)).toEqual(['research_during', 'research_during']);
  await page.locator('summary').filter({ hasText: 'Research for this rehearsal' }).click();
  await expect(page.getByText('The search could not be completed.', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Project guide' })).toHaveAttribute(
    'href',
    'https://example.org/guide'
  );
  await page.getByRole('button', { name: 'Reply', exact: true }).click();
  await expect(reply).toHaveValue('');
  expect(calls.map(call => call.purpose)).toEqual(['research_during', 'research_during', 'actor']);
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('button', { name: 'Actions for Protect Friday', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Open repetition', exact: true }).click();
  await expect(page.getByRole('tab', { name: 'Rehearse', exact: true })).toHaveAttribute(
    'aria-selected',
    'true'
  );
  await expect(reply).toBeVisible();
});

test('pause remains available during an actor request and preserves a newer unsent reply on resume', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = theatreAttempt();
  const state = theatreWorkspace(current);
  const response = Promise.withResolvers<void>();
  const calls: TrainingRunRequest[] = [];
  const controls: TrainingControl[] = [];
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: state }),
    },
    {
      url: `**/api/v1/training/attempts/${current.id}`,
      handler: route => route.fulfill({ json: current }),
    },
    {
      url: `**/api/v1/training/attempts/${current.id}/runs`,
      method: 'POST',
      handler: async (route, signal) => {
        const body: TrainingRunRequest = route.request().postDataJSON();
        calls.push(body);
        current.revision += 1;
        state.unfinished_run = {
          id: 'run',
          attempt_id: current.id,
          phase: 'running',
          outcome: null,
          failure_code: null,
          revoked: false,
          usage_state: 'pending',
          cost_eur: null,
          decision_available: false,
        };
        if (await waitForMockGate(response.promise, signal))
          await route.fulfill({ json: { execution_id: 'run' } });
      },
    },
    {
      url: `**/api/v1/training/attempts/${current.id}/controls`,
      method: 'POST',
      handler: route => {
        const body: TrainingControl = route.request().postDataJSON();
        controls.push(body);
        expect(body.revision).toBe(current.revision);
        current.phase =
          body.action === 'pause' ? 'paused' : body.action === 'resume' ? 'practising' : 'review';
        current.revision += 1;
        state.active_attempt_id = current.phase === 'review' ? null : current.id;
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: current.id,
            revision: current.revision,
            replayed: false,
            execution_id: null,
            checkpoint_id: null,
          } satisfies TrainingReceipt,
        });
      },
    },
    { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
    {
      url: '**/api/v1/training/commands/*/run',
      handler: route => {
        state.unfinished_run = null;
        current.usage.unavailable_runs = 1;
        return route.fulfill({
          json: {
            id: 'run',
            attempt_id: current.id,
            phase: 'closed',
            outcome: 'revoked',
            failure_code: null,
            revoked: true,
            usage_state: 'unavailable',
            cost_eur: null,
            decision_available: true,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/theatre');
  const reply = page.getByLabel('Your reply', { exact: true });
  await reply.fill('I cannot take this on.');
  await page.getByRole('button', { name: 'Reply', exact: true }).click();
  await expect.poll(() => calls.length).toBe(1);
  await reply.fill('A newer draft');
  await page.getByRole('button', { name: 'Pause', exact: true }).click();
  await expect.poll(() => controls.length).toBe(1);
  expect(controls[0]?.action).toBe('pause');
  await expect(
    page.getByText('Paused. Resume explicitly, stop, or choose a passage to retry.', {
      exact: true,
    })
  ).toBeVisible();
  response.resolve();
  await expect(
    page.getByText('Some usage is unavailable. The amounts shown are a subtotal.', { exact: true })
  ).toBeVisible();
  await page.getByRole('button', { name: 'Resume', exact: true }).click();
  await expect(reply).toHaveValue('A newer draft');
  await page.getByRole('button', { name: 'Stop and review', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Written feedback', exact: true })).toBeVisible();
  expect(controls.map(control => control.action)).toEqual(['pause', 'resume', 'stop']);
  expect(calls).toHaveLength(1);
});

test('a withdrawn or expired attempt disappears and is never replayed by refresh', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const current = theatreAttempt();
  current.evidence = [
    {
      id: 'piece',
      sequence: 1,
      speaker: 'person',
      provenance: 'typed',
      text: 'Private fiction canary',
      created_at: current.created_at,
    },
  ];
  const state = theatreWorkspace(current);
  let withdrawn = false;
  let unavailable = false;
  let writes = 0;
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/training/')) writes++;
  });
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: state }),
    },
    {
      url: `**/api/v1/training/attempts/${current.id}`,
      handler: route =>
        unavailable
          ? route.fulfill({ status: 503, json: { detail: 'controlled_unavailable' } })
          : withdrawn
            ? route.fulfill({ status: 410, json: { detail: 'training_expired' } })
            : route.fulfill({ json: current }),
    },
  ]);
  await page.goto('/en/dashboard/theatre');
  await expect(page.getByText('Private fiction canary', { exact: true })).toBeVisible();
  const reply = page.getByLabel('Your reply', { exact: true });
  await reply.fill('Words still being prepared');
  unavailable = true;
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect(page.getByRole('alert').filter({ hasText: 'could not' })).toBeVisible();
  await expect(reply).toHaveValue('Words still being prepared');
  await expect(page.getByRole('button', { name: 'Reply', exact: true })).toBeDisabled();
  unavailable = false;
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Reply', exact: true })).toBeEnabled();
  await expect(reply).toHaveValue('Words still being prepared');
  withdrawn = true;
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect(page.getByText('Private fiction canary', { exact: true })).toHaveCount(0);
  const blankTitle = page.getByLabel('Exercise title', { exact: true });
  await expect(blankTitle).toHaveValue('');
  const refreshed = page.waitForResponse(response =>
    new URL(response.url()).pathname.endsWith('/training/theatre')
  );
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await refreshed;
  await expect(blankTitle).toHaveValue('');
  await expect(page.getByText('Private fiction canary', { exact: true })).toHaveCount(0);
  expect(writes).toBe(0);
});
