/** The backend golden trace comes from a real graph, tool, model and accountant. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { test, expect, idleNotificationStream, waitForHydration } from '../fixtures';
import { discussionFixture, MAIN_DISCUSSION_ID } from '../fixtures/discussions';
import {
  debugObservationFixture,
  diagnosticEvent,
  diagnosticFrame,
} from '../fixtures/debug-observation';
import fr from '../../locales/fr/translation.json';
import { ObservationEventSchema } from '../../src/components/debug/contract';
import { scanPage } from '../a11y/scan';

const source: unknown = JSON.parse(
  readFileSync(resolve(__dirname, '../../../api/tests/fixtures/debug_execution.json'), 'utf8')
);
if (!Array.isArray(source)) throw new Error('Expected the backend execution fixture');
const events = source.map(value => ({
  ...ObservationEventSchema.parse(value),
  conversation_id: MAIN_DISCUSSION_ID,
  conversation_revision: 2,
}));

test('keeps turn 72 and reopens interrupted work with its known source verdict', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
}) => {
  const account = await authenticate({ language: 'fr', is_superuser: true });
  const debug = debugObservationFixture(page, apiNetworkGuard, []);
  await mockApi([...discussionFixture(account.id).routes, idleNotificationStream, ...debug.routes]);
  await page.goto('/fr/dashboard/chat');
  const toggle = page.getByRole('button', { name: fr.chat.debug_panel.title, exact: true });
  await toggle.click();
  await expect.poll(() => debug.nativeReads()).toBeGreaterThan(0);
  await expect.poll(() => debug.chatStreams[0]?.opened()).toBe(1);
  const turns = Array.from({ length: 72 }, (_, i) =>
    diagnosticEvent(i + 1, {
      run_id: `turn-${i + 1}`,
      producer_id: `00000000-0000-4000-8000-${String(i + 1).padStart(12, '0')}`,
      sequence: 1,
      kind: 'invocation',
      phase: 'started',
      status: 'running',
      observed_at: new Date(Date.UTC(2026, 11, 4, 12, 0, i)).toISOString(),
    })
  );
  const latest = turns[71];
  const node = {
    ...latest,
    kind: 'node' as const,
    phase: 'router',
    sequence: 2,
    event_id: diagnosticEvent(73).event_id,
  };
  const unused = {
    ...latest,
    kind: 'snapshot' as const,
    phase: 'source',
    status: 'unknown' as const,
    sequence: 3,
    event_id: diagnosticEvent(74).event_id,
    data: { enabled: false },
  };
  debug.chatStreams[0].send([...turns, node, unused].map(diagnosticFrame).join(''));
  const labels = fr.chat.debug_panel.observation;
  const select = page.getByRole('combobox', { name: labels.execution, exact: true });
  await expect(select).toHaveValue('turn-72');
  await expect(page.getByText(labels.statuses.not_used, { exact: true }).first()).toBeVisible();
  await toggle.click();
  await expect.poll(() => debug.counts().closed).toBe(2);
  const saved = await page.evaluate(() =>
    Object.values(sessionStorage).some(
      value =>
        typeof value === 'string' &&
        value.includes('"run_id":"turn-72"') &&
        value.includes('"source_status":"not_used"')
    )
  );
  expect(saved, 'the last visible source verdict reached the scrubbed session archive').toBe(true);
  // Work ends during the blind interval. No terminal frame or history is supplied on reconnect.
  await toggle.click();
  await expect(select).toHaveValue('turn-72');
  await expect(page.getByText(labels.statuses.incomplete, { exact: true }).first()).toBeVisible();
  await expect(page.getByText(labels.statuses.not_used, { exact: true }).first()).toBeVisible();
  await expect(page.getByText(labels.statuses.running, { exact: true })).toHaveCount(0);
  const retained = page.getByText(labels.evicted.replace('{{count}}', '52'), { exact: true });
  const lost = page.getByText(labels.losses.replace('{{count}}', '3'), { exact: true });
  await expect(retained).toBeVisible();
  debug.chatStreams[1].send('event: gap\ndata: {"dropped":3}\n\n');
  await expect(lost).toBeVisible();
  await toggle.click();
  await expect.poll(() => debug.counts().closed).toBe(4);
  await toggle.click();
  await expect(retained).toBeVisible();
  await expect(lost).toBeVisible();
  await toggle.click();
  await expect.poll(() => debug.counts().closed).toBe(6);
  const stopped = { ...debug.counts(), native: debug.nativeReads() };
  await page.setViewportSize({ width: 320, height: 850 });
  await page.waitForTimeout(5500);
  expect({ ...debug.counts(), native: debug.nativeReads() }).toEqual(stopped);
});

for (const [width, lng] of [
  [1280, 'en'],
  [320, 'fr'],
] as const) {
  test(`reads real execution inputs, outputs and comparable measures at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
    apiNetworkGuard,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    const account = await authenticate({ language: lng, is_superuser: true });
    const debug = debugObservationFixture(page, apiNetworkGuard, events);
    await mockApi([
      ...discussionFixture(account.id).routes,
      idleNotificationStream,
      ...debug.routes,
    ]);
    await page.goto(`/${lng}/dashboard/chat`);
    const title = lng === 'fr' ? 'Diagnostic d’exécution' : 'Execution diagnostics';
    const toggle = page.getByRole('button', { name: title, exact: true });
    await expect(page.getByText('Historique principal', { exact: true })).toBeVisible();
    await waitForHydration(page, `button[aria-label="${title}"]`);
    await toggle.click();
    const panel =
      width === 320
        ? page.getByRole('dialog')
        : page.getByRole('complementary', { name: 'Execution diagnostics' });
    await expect(panel).toBeVisible();
    await expect.poll(() => debug.chatStreams[0]?.opened()).toBe(1);
    const response = panel.getByRole('button', { name: /Response|Réponse/i }).last();
    await response.click();
    await expect(
      panel.getByText('Quel est mon prochain rendez-vous ?', { exact: true })
    ).toBeVisible();
    await expect(
      panel.getByText('Votre prochain rendez-vous est demain à 10 h : Consultation.', {
        exact: true,
      })
    ).toBeVisible();
    await expect(
      panel.getByRole('meter', { name: lng === 'fr' ? 'Cache lu' : 'Cache read' }).last()
    ).toHaveAttribute('aria-valuenow', '60');
    await page.screenshot({ path: testInfo.outputPath(`readable-step-${lng}.png`) });
    const a11y = await scanPage(page, testInfo, 'readable-execution');
    expect(a11y.blocking, a11y.summary).toEqual([]);
    for (const [view, amount] of [
      [lng === 'fr' ? 'Durées' : 'Durations', '800'],
      ['Tokens', '40'],
      ['Euros', '0.002'],
    ] as const) {
      await panel.getByRole('tab', { name: view, exact: true }).click();
      const comparison = panel.getByRole('region', { name: view, exact: true });
      await expect(comparison.getByRole('meter').first()).toHaveAttribute('aria-valuenow', amount);
      await comparison
        .getByRole('button', { name: lng === 'fr' ? 'Nœuds' : 'Nodes', exact: true })
        .click();
      await expect(comparison.getByRole('meter')).toHaveCount(1);
      await expect(comparison.getByText('synthetic-model', { exact: true })).toBeVisible();
      await expect(comparison.getByText('fixture-provider', { exact: true })).toBeVisible();
      await expect(
        comparison.getByText('synthetic-configured-alias', { exact: true })
      ).toBeVisible();
      await expect(
        comparison.getByText(lng === 'fr' ? 'Nœud' : 'Node', { exact: true })
      ).toBeVisible();
      await comparison
        .getByRole('button', { name: lng === 'fr' ? 'Modèles' : 'Models', exact: true })
        .click();
      await expect(comparison.getByRole('meter')).toHaveCount(1);
      await expect(
        comparison.getByText(lng === 'fr' ? 'Modèle' : 'Model', { exact: true })
      ).toBeVisible();
      await expect(comparison.getByText('synthetic-model', { exact: true })).toBeVisible();
      await expect(comparison.getByText('fixture-provider', { exact: true })).toBeVisible();
      await expect(
        comparison.getByText('synthetic-configured-alias', { exact: true })
      ).toBeVisible();
      await expect(comparison.getByRole('meter')).toHaveAttribute(
        'aria-valuenow',
        view === 'Durations' || view === 'Durées' ? '600' : amount
      );
      await comparison
        .getByRole('button', { name: lng === 'fr' ? 'Tous' : 'All', exact: true })
        .click();
      await expect(comparison.getByRole('meter')).toHaveCount(
        view === 'Durations' || view === 'Durées' ? 3 : 2
      );
      expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(
        true
      );
    }
    await page.screenshot({ path: testInfo.outputPath(`readable-costs-${lng}.png`) });
    const filteredA11y = await scanPage(page, testInfo, 'comparison-filters');
    expect(filteredA11y.blocking, filteredA11y.summary).toEqual([]);
    await panel
      .getByRole('tab', { name: lng === 'fr' ? 'Événements' : 'Events', exact: true })
      .click();
    const inputEvent = panel.getByRole('button', { name: /response/ }).first();
    await inputEvent.click();
    await expect(
      panel.getByText('Quel est mon prochain rendez-vous ?', { exact: true })
    ).toBeVisible();
    await panel
      .getByRole('button', { name: lng === 'fr' ? 'Fermer' : 'Close', exact: true })
      .click();
    await expect.poll(() => debug.counts().closed).toBe(2);
    const stopped = debug.counts();
    await page.waitForTimeout(5500);
    expect(debug.counts()).toEqual(stopped);
  });
}
