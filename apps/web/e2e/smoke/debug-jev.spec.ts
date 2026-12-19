/** A discussion's native calls, grouped by its turns, stay readable, bounded and revocable. */
import { test, expect, idleNotificationStream } from '../fixtures';
import { discussionFixture, MAIN_DISCUSSION_ID } from '../fixtures/discussions';
import { debugObservationFixture } from '../fixtures/debug-observation';
import type { JevCallTrace } from '../../src/types/jev';
import { scanPage } from '../a11y/scan';

for (const lng of ['en', 'fr'] as const) {
  test(`JEV diagnostics are readable, bounded and revocable (${lng})`, async ({
    page,
    authenticate,
    mockApi,
    apiNetworkGuard,
  }, testInfo) => {
    const errors: string[] = [];
    const unmatched: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('response', response => {
      if (response.status() === 501) unmatched.push(new URL(response.url()).pathname);
    });
    const account = await authenticate({ language: lng, is_superuser: true });
    const debug = debugObservationFixture(page, apiNetworkGuard);
    let reads = 0;
    let denied = false;
    let arrived = false;
    const discussions = new Set<string | null>();
    const trace: JevCallTrace = {
      id: 'native-call',
      // A turn of the discussion shown: work bound to no discussion is never here.
      run_id: 'execution-002',
      caller: 'jev_consultation_path',
      usage: 'consultation_path',
      started_at: '2026-09-28T12:00:00Z',
      requested_model: 'jev-1.13.0',
      reported_model: 'jev-1.13.0',
      duration_ms: 255,
      context: {
        text: '<script>window.jevInjected=true</script>\n' + 'Contexte synthétique 界 '.repeat(260),
        original_characters: 19000,
        omitted_characters: 13000,
      },
      response: {
        choice: 'email_unread',
        choice_label: 'Courriels non lus',
        confidence: 0.7,
        probabilities: [{ key: 'email_unread', label: 'Courriels non lus', probability: 0.7 }],
        omitted_candidates: 0,
      },
      outcome: 'low_confidence',
      action: 'fallback',
      action_target: 'planner',
      status_code: null,
      input_tokens: 300,
      output_tokens: 2,
      cost_eur: 0.00001134,
    };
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
          discussions.add(new URL(route.request().url()).searchParams.get('conversation_id'));
          await route.fulfill(
            denied
              ? { status: 403, json: { detail: 'Permission denied' } }
              : { json: { calls: arrived ? [trace] : [], limit: 30, retention_seconds: 3600 } }
          );
        },
      },
    ]);
    await page.goto(`/${lng}/dashboard/chat`);
    const toggle = page.getByRole('button', {
      name: lng === 'fr' ? 'Diagnostic d’exécution' : 'Execution diagnostics',
      exact: true,
    });
    await expect(toggle).toBeVisible({ timeout: 60_000 });
    expect(reads).toBe(0);
    await toggle.focus();
    await page.keyboard.press('Enter');
    // Both capture and reads start before JEV is selected; changing tabs owns neither.
    await expect.poll(() => reads).toBeGreaterThan(0);
    expect(debug.counts().created).toBe(2);
    const beforeArrival = reads;
    arrived = true;
    // A native call finishes later while the human execution view stays selected.
    await expect.poll(() => reads, { timeout: 12000 }).toBeGreaterThan(beforeArrival);
    await expect(
      page.getByRole('tab', { name: lng === 'fr' ? 'Étapes' : 'Steps', exact: true })
    ).toHaveAttribute('aria-selected', 'true');
    await page
      .getByRole('tab', { name: lng === 'fr' ? 'Appels JEV' : 'JEV calls', exact: true })
      .click();
    // Grouped by chat turn, as the execution view: one turn here, shown.
    const turns = page.getByRole('combobox', {
      name: lng === 'fr' ? 'Tour de chat' : 'Chat turn',
      exact: true,
    });
    await expect(turns).toHaveValue('execution-002');
    await expect(turns.getByRole('option')).toHaveCount(1);
    await page
      .getByText(lng === 'fr' ? 'Détails techniques' : 'Technical details', { exact: true })
      .click();
    await expect(page.getByText('execution-002', { exact: true })).toBeVisible();
    const article = page.getByRole('article').filter({ hasText: 'execution-002' });
    await expect(
      article.getByText(
        lng === 'fr' ? 'Traitement existant sollicité' : 'Existing processing requested'
      )
    ).toBeVisible();
    await article
      .getByText(lng === 'fr' ? 'Contexte envoyé' : 'Submitted context', { exact: true })
      .click();
    const context = article.getByRole('region', {
      name: lng === 'fr' ? 'Contexte envoyé' : 'Submitted context',
    });
    // A source's markup reads as text in its one scrolling box, and never runs.
    await expect(context).toContainText('<script>window.jevInjected=true</script>');
    await context.focus();
    await page.keyboard.press('PageDown');
    await expect.poll(() => context.evaluate(element => element.scrollTop)).toBeGreaterThan(0);
    expect(await page.evaluate(() => 'jevInjected' in window)).toBe(false);
    // The cut is counted in the reader's language, with its own thousands separator.
    await expect(
      article.getByText(
        lng === 'fr'
          ? /13.000 caractères du diagnostic non affichés sur 19.000\./
          : /13,000 of 19,000 diagnostic characters not displayed\./
      )
    ).toBeVisible();
    // Exercise the real resizable panel at its narrowest width.
    const splitter = page.getByRole('separator');
    await splitter.focus();
    await page.keyboard.press('Home');
    expect(await article.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(
      true
    );
    await article
      .getByText(lng === 'fr' ? 'Contexte envoyé' : 'Submitted context', { exact: true })
      .click();
    await article
      .getByText(lng === 'fr' ? 'Détails techniques' : 'Technical details', { exact: true })
      .click();
    await article.getByRole('heading').first().scrollIntoViewIfNeeded();
    await page.screenshot({ path: testInfo.outputPath(`jev-debug-${lng}.png`) });
    const { blocking, summary } = await scanPage(page, testInfo, `jev-debug-${lng}`);
    expect(blocking, summary).toEqual([]);
    const refresh = page.getByRole('button', {
      name: lng === 'fr' ? 'Actualiser' : 'Refresh',
      exact: true,
    });
    denied = true;
    await refresh.focus();
    await page.keyboard.press('Enter');
    await expect(
      page.getByRole('alert').filter({ hasText: lng === 'fr' ? 'accès retiré' : 'access removed' })
    ).toBeVisible();
    await expect(page.getByText('execution-002')).toHaveCount(0);
    await expect(
      page.getByRole('button', { name: lng === 'fr' ? 'Réessayer' : 'Retry', exact: true })
    ).toBeFocused();
    denied = false;
    trace.action = 'observed';
    trace.usage = 'observe_journal';
    trace.observed_result_origin = 'extraction_proposal';
    trace.observed_result = {
      text: '{"action":"create","content":"Synthetic journal proposal"}',
      original_characters: 65,
      omitted_characters: 0,
    };
    await page.keyboard.press('Enter');
    await expect(
      page.getByText(lng === 'fr' ? 'Observation uniquement' : 'Observation only', { exact: true })
    ).toBeVisible();
    await page
      .getByText(
        lng === 'fr'
          ? 'Proposition du modèle génératif d’extraction (avant validation)'
          : 'Generative extraction model proposal (before validation)',
        { exact: true }
      )
      .click();
    await expect(page.getByText('Synthetic journal proposal', { exact: true })).toBeVisible();
    await page
      .getByText(lng === 'fr' ? 'Détails techniques' : 'Technical details', { exact: true })
      .click();
    await expect(page.getByText('execution-002', { exact: true })).toBeVisible();
    await toggle.click();
    await expect(page.getByText('execution-002')).toHaveCount(0);
    const stoppedReads = reads;
    await page.waitForTimeout(5500);
    expect(reads).toBe(stoppedReads);
    expect(errors).toEqual([]);
    expect(unmatched).toEqual([]);
    // Every history read named the discussion shown, never the whole account.
    expect([...discussions]).toEqual([MAIN_DISCUSSION_ID]);
  });
}
