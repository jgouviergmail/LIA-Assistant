/** Five appointments remain explainable across batching, caching and inactive tabs. */
import { test, expect, idleNotificationStream } from '../fixtures';
import { discussionFixture } from '../fixtures/discussions';
import { debugObservationFixture, diagnosticEvent } from '../fixtures/debug-observation';
import type { JevCallTrace } from '../../src/types/jev';
import { scanPage } from '../a11y/scan';
import fr from '../../locales/fr/translation.json';

const answer = {
  choice: 'personal',
  choice_label: 'Personnel',
  confidence: 1,
  probabilities: [{ key: 'personal', label: 'Personnel', probability: 1 }],
  omitted_candidates: 0,
};
function nativeCall(index: number): JevCallTrace {
  return {
    id: `00000000-0000-4000-8000-${String(index + 1).padStart(12, '0')}`,
    run_id: 'execution-001',
    caller: 'event_classification',
    usage: 'event_classification',
    started_at: '2026-12-04T10:15:00Z',
    requested_model: 'synthetic',
    reported_model: 'synthetic',
    duration_ms: 164,
    question_count: 1,
    context: { text: '{}', original_characters: 2, omitted_characters: 0 },
    response: null,
    responses: { i0_category: answer },
    decision_labels: { i0_category: `Rendez-vous ${index}` },
    outcome: 'classified',
    action: 'preview',
    action_target: null,
    status_code: null,
    input_tokens: 808,
    output_tokens: 40,
    cost_eur: 0.000034,
  };
}

for (const width of [1280, 320]) {
  test(`JEV shows every appointment and every real call at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
    apiNetworkGuard,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    const account = await authenticate({ language: 'fr', is_superuser: true });
    const cached = Array.from({ length: 4 }, (_, index) =>
      diagnosticEvent(index + 1, {
        kind: 'snapshot',
        phase: 'jev_classification_cache',
        status: 'completed',
        data: {
          usage: 'event_classification',
          source: 'cache',
          name: `Rendez-vous en cache ${index}`,
          result: { category: 'personal', evaluated_at: '2026-12-04T10:13:00Z' },
          input: { summary: `Rendez-vous en cache ${index}` },
          tokens_in: 0,
          tokens_out: 0,
          cost_eur: '0',
        },
      })
    );
    const debug = debugObservationFixture(page, apiNetworkGuard, cached);
    let reads = 0;
    let denied = false;
    let historyUnavailable = false;
    let calls: JevCallTrace[] = [];
    await mockApi([
      ...discussionFixture(account.id).routes,
      ...debug.routes,
      { url: '**/api/v1/habits/presence', json: {} },
      { url: '**/api/v1/telephony/calls*', method: 'GET', json: [] },
      { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
      idleNotificationStream,
      { url: '**/api/v1/briefing/companion-context', json: { timezone: 'UTC', weather: null } },
      { url: '**/api/v1/psyche/settings', json: { enabled: false } },
      { url: '**/api/v1/skills*', json: { skills: [] } },
      { url: '**/api/v1/chat/shortcuts*', json: { shortcuts: [] } },
      { url: '**/api/v1/chat/suggestions*', json: { suggestions: [] } },
      {
        url: '**/api/v1/system-settings/debug-panel-status',
        json: { enabled: true, user_access_available: false },
      },
      {
        url: '**/api/v1/debug/jev?*',
        handler: async route => {
          reads++;
          if (denied) return route.fulfill({ status: 403, json: { detail: 'Permission denied' } });
          if (historyUnavailable) return route.fulfill({ status: 503, json: {} });
          await route.fulfill({ json: { calls, limit: 30, retention_seconds: 3600 } });
        },
      },
    ]);
    await page.goto('/fr/dashboard/chat');
    const toggle = page.getByRole('button', { name: 'Diagnostic d’exécution', exact: true });
    await expect(toggle).toBeVisible({ timeout: 60000 });
    expect(reads).toBe(0);
    await toggle.click();
    await expect.poll(() => reads).toBeGreaterThan(0);
    const before = reads;
    calls = [nativeCall(4)];
    await expect.poll(() => reads, { timeout: 12000 }).toBeGreaterThan(before);
    await page.getByRole('tab', { name: 'Appels JEV', exact: true }).click();
    await expect(page.getByText('Appels réseau affichés : 1', { exact: true })).toBeVisible();
    await expect(page.getByText('Résultats lus dans le cache : 4', { exact: true })).toBeVisible();
    for (let index = 0; index < 4; index++)
      await expect(page.getByText(`Rendez-vous en cache ${index}`, { exact: true })).toBeVisible();
    await expect(page.getByText('Rendez-vous 4', { exact: true })).toBeVisible();
    await page.screenshot({ path: testInfo.outputPath(`jev-cache-${width}.png`) });

    const refresh = page.getByRole('button', { name: 'Actualiser', exact: true });
    calls = [
      {
        ...nativeCall(0),
        question_count: 5,
        responses: Object.fromEntries(
          Array.from({ length: 5 }, (_, i) => [`i${i}_category`, answer])
        ),
        decision_labels: Object.fromEntries(
          Array.from({ length: 5 }, (_, i) => [`i${i}_category`, `Rendez-vous ${i}`])
        ),
      },
    ];
    await refresh.click();
    await expect(page.getByText('Questions envoyées : 5', { exact: true })).toBeVisible();
    await expect(page.getByText('Réponses reçues : 5', { exact: true })).toBeVisible();
    await expect(page.getByRole('article')).toHaveCount(1);
    for (let index = 0; index < 5; index++)
      await expect(page.getByText(`Rendez-vous ${index}`, { exact: true })).toBeVisible();
    expect(
      await page
        .getByRole('article')
        .evaluate(element => element.scrollWidth <= element.clientWidth)
    ).toBe(true);
    const { blocking, summary } = await scanPage(page, testInfo, `jev-batch-${width}`);
    expect(blocking, summary).toEqual([]);

    calls = Array.from({ length: 5 }, (_, i) => nativeCall(i));
    await refresh.click();
    await expect(page.getByRole('article')).toHaveCount(5);
    await expect(page.getByText('Appels réseau affichés : 5', { exact: true })).toBeVisible();
    // The backend guard holds these label keys equal to every registered usage.
    const usages = Object.entries(fr.settings.admin.jev.usages);
    calls = usages.map(([usage], index) => ({ ...nativeCall(index), usage, caller: usage }));
    await refresh.click();
    await expect(page.getByRole('article')).toHaveCount(usages.length);
    for (const [, label] of usages)
      await expect(page.getByRole('heading', { name: label, exact: true })).toBeVisible();
    expect(
      await page
        .getByRole('article')
        .evaluateAll(elements =>
          elements.every(element => element.scrollWidth <= element.clientWidth)
        )
    ).toBe(true);
    const executionTab = page.getByRole('tab', {
      name: fr.chat.debug_panel.observation.execution,
      exact: true,
    });
    await executionTab.click();
    const burst = Array.from({ length: 35 }, (_, i) => nativeCall(i));
    calls = burst.slice(-30);
    debug.nativeStreams[0].send(
      burst.map(call => `event: jev_call\ndata: ${JSON.stringify(call)}\n\n`).join('')
    );
    // A full polling interval on the execution tab, then the first five can only come from live delivery.
    const preBurstReads = reads;
    await expect.poll(() => reads, { timeout: 12000 }).toBeGreaterThan(preBurstReads);
    await page.getByRole('tab', { name: 'Appels JEV', exact: true }).click();
    await expect(page.getByRole('article')).toHaveCount(35);
    await expect(page.getByText('Appels réseau affichés : 35', { exact: true })).toBeVisible();
    for (const i of [0, 1, 2, 3, 4, 34])
      await expect(page.getByText(`Rendez-vous ${i}`, { exact: true })).toBeVisible();
    historyUnavailable = true;
    await refresh.click();
    await expect(page.getByText(fr.chat.debug_panel.jev.historyUnavailable)).toBeVisible();
    debug.nativeStreams[0].send(`event: jev_call\ndata: ${JSON.stringify(nativeCall(35))}\n\n`);
    await expect(page.getByRole('article')).toHaveCount(36);
    historyUnavailable = false;
    await refresh.click();
    await expect(page.getByText(fr.chat.debug_panel.jev.historyUnavailable)).toHaveCount(0);
    await expect(page.getByRole('article')).toHaveCount(36);
    denied = true;
    await refresh.click();
    await expect(page.getByRole('article')).toHaveCount(0);
    await expect(page.getByText('Rendez-vous en cache 0', { exact: true })).toHaveCount(0);
    await expect.poll(() => debug.nativeStreams[0].closed()).toBeGreaterThan(0);
    if (width < 1024) await page.keyboard.press('Escape');
    else await toggle.click();
    const stopped = reads;
    const renewed = debug.counts().renewed;
    await page.waitForTimeout(5500);
    expect(reads).toBe(stopped);
    expect(debug.counts().renewed).toBe(renewed);
  });
}
