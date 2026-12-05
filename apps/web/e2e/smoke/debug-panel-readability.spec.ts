/**
 * A realistic execution reads at a glance: each short value stands on its label's line,
 * a model's prompt and answer read as messages, every cut is stated where it happened,
 * and nothing overflows the panel — on a desktop side panel and in a phone's dialog,
 * in the light, dark and OLED themes. Captures are kept only when E2E_SHOT_DIR is set.
 */
import { test, expect, idleNotificationStream, waitForHydration } from '../fixtures';
import { discussionFixture } from '../fixtures/discussions';
import { debugObservationFixture, diagnosticEvent } from '../fixtures/debug-observation';
import { keepShot } from '../fixtures/evidence';
import en from '../../locales/en/translation.json';
import fr from '../../locales/fr/translation.json';
import type { ObservationEvent } from '../../src/components/debug/contract';
import { scanPage } from '../a11y/scan';

const SYSTEM_HEAD =
  'You are LIA, a personal assistant who knows the person.\n' +
  'Answer in the person’s language, with the facts the tools returned.\n'.repeat(24);
const SYSTEM_TAIL = 'Current date: 2026-12-04. Time zone: Europe/Paris.\n';
const QUESTION = 'Quels sont mes trois prochains rendez-vous ?';
const ANSWER =
  'Voici tes trois prochains rendez-vous :\n\n1. Dentiste, vendredi à 9 h 30, Paris.\n' +
  '2. Point d’équipe, lundi à 10 h, en visio.\n3. Dîner chez Claire, mardi à 20 h.';
const TASK = '00000000-0000-c000-2000-000000000001';

function system(omitted: number) {
  return {
    role: 'system',
    content: { __cut__: { head: SYSTEM_HEAD, tail: SYSTEM_TAIL, omitted } },
  };
}

function bill(
  sequence: number,
  phase: string,
  operation: string,
  figures: Record<string, unknown>
) {
  return diagnosticEvent(sequence, {
    kind: 'llm',
    phase,
    operation_id: operation,
    status: 'success',
    elapsed_ms: Number(figures.duration_ms),
    data: { settled: false, billing_record: true, node_name: phase, call_type: 'chat', ...figures },
  });
}

/** One Pipeline turn as the producers would write it: nodes, models, a tool, snapshots. */
function realisticExecution(): ObservationEvent[] {
  let sequence = 0;
  const next = (patch: Partial<ObservationEvent>) => diagnosticEvent(++sequence, patch);
  return [
    next({ kind: 'invocation', phase: 'started', status: 'running', data: { kind: 'graph' } }),
    next({
      phase: 'router',
      operation_id: 'node-router',
      status: 'running',
      data: {
        graph_task_id: TASK,
        inputs: {
          message_count: 14,
          last_message: { role: 'human', content: QUESTION },
          current_turn_id: 7,
          user_language: 'fr',
          user_timezone: 'Europe/Paris',
          execution_mode: 'pipeline',
          personality_instruction: { __summary__: { kind: 'text', count: 1840 } },
          registry: { __summary__: { kind: 'items', count: 12 } },
          query_intelligence: { __summary__: { kind: 'object', type: 'QueryIntelligence' } },
        },
      },
    }),
    next({
      kind: 'llm',
      phase: 'query_analyzer',
      operation_id: 'llm-analyzer',
      parent_id: 'node-router',
      status: 'running',
      // The server marks a fact whose copy it cut as partial.
      availability: 'partial',
      data: {
        provider: 'openai',
        requested_model: 'gpt-5.4-mini',
        inputs: [[system(41_250), { role: 'human', content: QUESTION }]],
      },
    }),
    next({
      kind: 'llm',
      phase: 'query_analyzer',
      operation_id: 'llm-analyzer',
      parent_id: 'node-router',
      status: 'success',
      elapsed_ms: 1830,
      data: {
        outputs: [
          {
            role: 'ai',
            content: '{"intent":"search","domains":["event"],"route_to":"planner"}',
            finish_reason: 'stop',
          },
        ],
      },
    }),
    bill(++sequence, 'query_analyzer', 'llm-analyzer', {
      model_name: 'gpt-5.4-mini-2026-10-01',
      requested_model: 'gpt-5.4-mini',
      provider: 'openai',
      llm_type: 'query_analyzer',
      tokens_in: 11192,
      tokens_out: 489,
      tokens_cache: 8192,
      tokens_cache_write: 0,
      cost_eur: '0.002914',
      temperature: 0.2,
      max_output_tokens: 4096,
      reasoning_level: 'low',
      duration_ms: 1830,
      params_digest: 'a1b2c3d4e5',
    }),
    next({
      phase: 'router',
      operation_id: 'node-router',
      status: 'completed',
      elapsed_ms: 2140,
      data: {
        graph_task_id: TASK,
        outputs: {
          query_intelligence: {
            original_query: QUESTION,
            english_query: 'What are my next three appointments?',
            immediate_intent: 'search',
            immediate_confidence: 0.93,
            user_goal: 'find_info',
            goal_reasoning: 'The person wants the next entries of their agenda.',
            domains: ['event'],
            primary_domain: 'event',
            route_to: 'planner',
            confidence: 0.91,
            turn_type: 'ACTION',
            reasoning_trace: ['Agenda request', 'Next three events', 'No reference to resolve'],
          },
          routing_history: [
            {
              intention: 'actionable',
              confidence: 0.91,
              context_label: 'calendar',
              next_node: 'planner',
              domains: ['event'],
              reasoning: 'Agenda request.',
            },
          ],
        },
      },
    }),
    next({ phase: 'planner', operation_id: 'node-planner', status: 'running', data: {} }),
    next({
      phase: 'planner',
      operation_id: 'node-planner',
      status: 'completed',
      elapsed_ms: 3120,
      data: {
        outputs: {
          execution_plan: {
            plan_id: 'plan-7',
            execution_mode: 'sequential',
            steps: [
              {
                step_id: 's1',
                step_type: 'TOOL',
                tool_name: 'search_events_tool',
                parameters: { max_results: 3, time_min: '2026-12-04T00:00:00+01:00' },
                depends_on: [],
              },
            ],
            estimated_cost_usd: 0.001,
          },
          planning_result: {
            success: true,
            error: null,
            used_template: false,
            used_panic_mode: false,
            used_generative: true,
            estimated_tokens_used: 4210,
            estimated_tokens_saved: 18300,
            catalogue: {
              tool_count: 2,
              token_estimate: 4210,
              domains: ['event'],
              tools: ['search_events_tool', 'get_event_details_tool'],
            },
          },
        },
      },
    }),
    next({ phase: 'task_orchestrator', operation_id: 'node-orch', status: 'running', data: {} }),
    next({
      kind: 'tool',
      phase: 'search_events_tool',
      operation_id: 'tool-1',
      parent_id: 'node-orch',
      status: 'running',
      data: { inputs: { max_results: 3, time_min: '2026-12-04T00:00:00+01:00' } },
    }),
    next({
      kind: 'tool',
      phase: 'search_events_tool',
      operation_id: 'tool-1',
      parent_id: 'node-orch',
      status: 'success',
      elapsed_ms: 640,
      data: {
        outputs: {
          success: true,
          message: '3 events',
          structured_data: {
            events: [
              { title: 'Dentiste', start: '2026-12-05T09:30:00+01:00', location: 'Paris' },
              { title: 'Point d’équipe', start: '2026-12-07T10:00:00+01:00', location: 'Visio' },
              { title: 'Dîner chez Claire', start: '2026-12-08T20:00:00+01:00', location: null },
            ],
          },
          api_key: { __redacted__: 'credential' },
        },
      },
    }),
    next({
      phase: 'task_orchestrator',
      operation_id: 'node-orch',
      status: 'completed',
      elapsed_ms: 720,
      data: { outputs: { completed_steps: { s1: { success: true, duration_ms: 640 } } } },
    }),
    next({
      kind: 'snapshot',
      phase: 'parameter_clamped',
      data: { detail: 'max_results.max' },
    }),
    next({ phase: 'response', operation_id: 'node-response', status: 'running', data: {} }),
    next({
      kind: 'llm',
      phase: 'response',
      operation_id: 'llm-response',
      parent_id: 'node-response',
      status: 'running',
      availability: 'partial',
      data: {
        provider: 'anthropic',
        requested_model: 'claude-sonnet',
        inputs: [
          [
            system(96_400),
            { role: 'human', content: 'Bonjour LIA' },
            { role: 'ai', content: 'Bonjour ! Comment puis-je t’aider ?' },
            { role: 'human', content: QUESTION },
          ],
        ],
      },
    }),
    next({
      kind: 'llm',
      phase: 'response',
      operation_id: 'llm-response',
      parent_id: 'node-response',
      status: 'success',
      elapsed_ms: 4210,
      data: {
        outputs: [
          {
            role: 'ai',
            content: [
              { type: 'reasoning', text: 'Three events were found; list them in order.' },
              { type: 'text', text: ANSWER },
            ],
            finish_reason: 'end_turn',
          },
        ],
      },
    }),
    bill(++sequence, 'response', 'llm-response', {
      model_name: 'claude-sonnet-20261101',
      requested_model: 'claude-sonnet',
      provider: 'anthropic',
      llm_type: 'response',
      tokens_in: 27619,
      tokens_out: 2086,
      tokens_cache: 0,
      tokens_cache_write: 24805,
      cost_eur: '0.036357',
      temperature: 0.7,
      max_output_tokens: 8192,
      reasoning_level: 'medium',
      duration_ms: 4210,
      params_digest: 'f6e7d8c9b0',
    }),
    next({
      phase: 'response',
      operation_id: 'node-response',
      status: 'completed',
      elapsed_ms: 4380,
      data: { outputs: { messages: [{ role: 'ai', content: ANSWER }] } },
    }),
    next({ kind: 'summary', phase: 'done', status: 'completed', data: {} }),
    next({
      kind: 'invocation',
      phase: 'closed',
      status: 'completed',
      elapsed_ms: 9840,
      data: { transport_status: 'completed' },
    }),
  ];
}

/** A short value stands on its label's line: same top, to the right of it. */
async function expectOnOneLine(row: import('@playwright/test').Locator) {
  const term = await row.locator('dt').boundingBox();
  const value = await row.locator('dd').first().boundingBox();
  expect(term && value).toBeTruthy();
  if (!term || !value) return;
  expect(Math.abs(term.y - value.y)).toBeLessThan(4);
  expect(value.x).toBeGreaterThan(term.x + term.width - 1);
}

for (const sample of [
  { lng: 'fr', width: 1600, height: 3200, theme: 'light' },
  { lng: 'en', width: 1600, height: 3200, theme: 'dark' },
  { lng: 'fr', width: 1600, height: 3200, theme: 'oled' },
  { lng: 'fr', width: 390, height: 2800, theme: 'light' },
  { lng: 'en', width: 320, height: 2800, theme: 'dark' },
] as const) {
  test(`reads a realistic execution at ${sample.width}px, ${sample.theme}, ${sample.lng}`, async ({
    page,
    authenticate,
    mockApi,
    apiNetworkGuard,
  }, testInfo) => {
    const labels = (sample.lng === 'fr' ? fr : en).chat.debug_panel;
    const tag = `${sample.width}-${sample.theme}-${sample.lng}`;
    await page.setViewportSize({ width: sample.width, height: sample.height });
    const account = await authenticate({ language: sample.lng, is_superuser: true });
    const debug = debugObservationFixture(page, apiNetworkGuard, realisticExecution());
    await mockApi([
      ...discussionFixture(account.id).routes,
      idleNotificationStream,
      ...debug.routes,
    ]);
    await page.goto(`/${sample.lng}/dashboard/chat`);
    await waitForHydration(page, `button[aria-label="${labels.title}"]`);
    await page.evaluate(theme => {
      document.documentElement.classList.toggle('dark', theme !== 'light');
      document.documentElement.toggleAttribute('data-oled', theme === 'oled');
    }, sample.theme);
    await page.getByRole('button', { name: labels.title, exact: true }).click();
    const panel =
      sample.width < 1024
        ? page.getByRole('dialog')
        : page.getByRole('complementary', { name: labels.title });
    await expect(panel).toBeVisible();
    await expect.poll(() => debug.chatStreams[0]?.opened()).toBe(1);
    const observation = labels.observation;
    await expect(
      panel.getByRole('tab', { name: observation.views.steps, exact: true })
    ).toHaveAttribute('aria-selected', 'true');
    await keepShot(panel, `debug-steps-${tag}.png`);

    // The model call that wrote the answer: its prompt as messages, its cut stated.
    const answerTitle = new RegExp(observation.phases.response);
    const answerCall = panel
      .getByRole('button', { name: answerTitle })
      .filter({ hasText: observation.kinds.llm });
    await answerCall.click();
    const card = answerCall.locator('xpath=ancestor::li[1]');
    const figure = sample.lng === 'fr' ? '96 400' : '96,400';
    // One honest notice for the step, then the cut itself where it happened.
    await expect(
      card.getByText(observation.capture.characters_other.replace('{{formatted}}', figure), {
        exact: false,
      })
    ).toBeVisible();
    await expect(card.getByText(QUESTION, { exact: true }).first()).toBeVisible();
    await card.getByText(observation.roles.system, { exact: true }).first().click();
    const cut = observation.markers.cut_other.replace('{{formatted}}', figure);
    await expect(card.getByText(cut).first()).toBeVisible();
    await expect(card.getByText(/Dentiste, vendredi à 9 h 30/).first()).toBeVisible();
    const provider = card
      .locator('dl > div')
      .filter({ has: page.getByText(observation.fields.provider, { exact: true }) });
    await expectOnOneLine(provider.first());
    await keepShot(card, `debug-model-call-${tag}.png`);

    // The analysis node: its decisions as fields, each short one on its own line.
    const router = panel
      .getByRole('button', { name: new RegExp(observation.phases.router) })
      .filter({ hasText: observation.kinds.node });
    await router.click();
    const routerCard = router.locator('xpath=ancestor::li[1]');
    await expect(routerCard.getByText('planner', { exact: true }).first()).toBeVisible();
    await expectOnOneLine(
      routerCard
        .locator('dl > div')
        .filter({ has: page.getByText(observation.fields.route_to, { exact: true }) })
        .first()
    );
    await keepShot(routerCard, `debug-node-${tag}.png`);

    // The panel never overflows sideways, whatever the width.
    expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(
      true
    );
    const a11y = await scanPage(page, testInfo, `debug-readability-${tag}`);
    expect(a11y.blocking, a11y.summary).toEqual([]);

    await panel.getByRole('tab', { name: observation.views.tokens, exact: true }).click();
    await keepShot(panel, `debug-tokens-${tag}.png`);
    await panel.getByRole('tab', { name: observation.views.events, exact: true }).click();
    await panel
      .getByRole('button', { name: /search_events_tool/ })
      .last()
      .click();
    await keepShot(panel, `debug-events-${tag}.png`);
    expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(
      true
    );
  });
}
