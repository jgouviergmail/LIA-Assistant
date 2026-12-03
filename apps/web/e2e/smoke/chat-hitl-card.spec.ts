/**
 * Chat journey — HITL approval card (Lot 1 P1-V1).
 *
 * Hermetic: the pending interrupt is served by the mocked
 * GET /agents/hitl/pending (rehydration path — the card cannot come from
 * archived history), the POST /agents/chat/stream response is a mocked SSE
 * body, everything else dies on the 501 catch-all. Proves in a real browser
 * accessibility tree that:
 *   - the card rehydrates from a pending interrupt (no message sent);
 *   - a one-click cancel resolves it (Annulé badge, buttons gone);
 *   - a stale decision (error hitl_decision_stale) expires it;
 *   - a typed reply while the card is shown resolves it via_text.
 *
 * No backend, LLM, or paid provider is contacted.
 */
import {
  baseRoutes,
  CONVERSATION,
  PENDING_TOOL_CONFIRMATION,
  sseDone,
} from '../fixtures/chat-approval';
import type { Page, Route } from '@playwright/test';
import en from '../../locales/en/translation.json';
import AxeBuilder from '@axe-core/playwright';
import { test, expect, waitForHydration, waitForMockGate } from '../fixtures';
import { expectNoOverflow, prepareTheme } from './overflow-report';

/** Pending egress question (ADR-298): a script asks to reach a host nobody
 * permitted yet; the card offers THREE answers and names what would travel. */
const PENDING_SANDBOX_EGRESS = {
  message_id: 'hitl_e2e_egress_1',
  action_requests: [
    {
      type: 'draft_critique',
      draft_type: 'sandbox_egress',
      draft_id: 'draft_e2e_egress',
      draft_content: {
        hosts: ['api.search.brave.com', 'status.example.org'],
        hosts_unknown: ['status.example.org'],
        purpose: 'vérifier si le service répond',
        data_summary: { counts: { email: 4, contact: 2 }, available: true, language: 'fr' },
      },
      available_actions: [
        { action: 'confirm', label: 'allow_with_data', style: 'primary' },
        { action: 'confirm_without_data', label: 'allow_without_data', style: 'secondary' },
        { action: 'cancel', label: 'refuse', style: 'destructive' },
      ],
      registry_ids: ['draft_e2e_egress'],
    },
  ],
  draft_id: 'draft_e2e_egress',
  interrupt_ts: '2026-09-18T10:00:00+00:00',
  generated_question: 'Le script peut-il joindre status.example.org ?',
};

/** SSE body: the typed stale error the router emits for an expired decision. */
function sseStale(): string {
  return (
    'data: {"type":"error","content":"Cette demande n\'est plus active.",' +
    '"metadata":{"error_code":"hitl_decision_stale"}}\n\n' +
    'data: {"type":"done","content":"","metadata":null}\n\n'
  );
}

const CARD = 'section[aria-label="Approbation requise"]';

test.describe('chat HITL approval card', () => {
  test('rehydrates from a pending interrupt without sending a message', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    await mockApi(baseRoutes(PENDING_TOOL_CONFIRMATION, sseDone));

    await page.goto('/fr/dashboard/chat');

    const card = page.locator(CARD);
    await expect(card).toBeVisible();
    await expect(card.getByText('send_email_tool')).toBeVisible();
    await expect(card.getByRole('button', { name: 'Confirmer' })).toBeEnabled();
    await expect(card.getByRole('button', { name: 'Annuler' })).toBeEnabled();
  });

  test('one-click cancel clears the card when the turn completes', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    await mockApi(baseRoutes(PENDING_TOOL_CONFIRMATION, sseDone));

    await page.goto('/fr/dashboard/chat');
    const card = page.locator(CARD);
    await card.getByRole('button', { name: 'Annuler' }).click();

    // User feedback 2026-07-19: no lingering resolved card — the reply
    // bubble is the outcome feedback, the card disappears at done.
    await expect(card).toHaveCount(0);
  });

  test('a stale decision expires the card', async ({ page, authenticate, mockApi }) => {
    await authenticate();
    await mockApi(baseRoutes(PENDING_TOOL_CONFIRMATION, sseStale));

    await page.goto('/fr/dashboard/chat');
    const card = page.locator(CARD);
    await card.getByRole('button', { name: 'Confirmer' }).click();

    await expect(card.getByText("Cette demande n'est plus active.")).toBeVisible();
    await expect(card.getByRole('button')).toHaveCount(0);
  });

  test('a typed reply while the card is shown resolves it via_text', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    await mockApi(baseRoutes(PENDING_TOOL_CONFIRMATION, sseDone));

    await page.goto('/fr/dashboard/chat');
    const card = page.locator(CARD);
    await expect(card).toBeVisible();

    const textarea = page.locator('textarea');
    await textarea.fill('En fait, laisse tomber.');
    await textarea.press('Enter');

    // The via_text resolution is transient (badge visible while streaming,
    // component-tested); at done the card is cleared entirely.
    await expect(card).toHaveCount(0);
  });
});

const DRAFT_CARD = 'section[aria-label="Brouillon à valider"]';

test.describe('chat HITL egress question (ADR-298)', () => {
  for (const width of [1280, 390]) {
    test(`scheduled question stays actionable after later messages at ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      let release!: () => void;
      const gate = new Promise<void>(resolve => {
        release = resolve;
      });
      const state = { pending: false, arrived: false, later: false, unavailable: false };
      const decisions: Array<{ message_id?: string; action?: string }> = [];
      let pendingReads = 0;
      const question = 'Un script souhaite accéder à Internet pour vérifier un service.';
      const rows = () =>
        [
          ...(state.arrived
            ? [
                {
                  id: '00000000-0000-4000-8000-000000000101',
                  conversation_id: CONVERSATION.id,
                  role: 'assistant',
                  content: question,
                  created_at: '2026-10-06T09:00:00Z',
                  message_metadata: { is_hitl_question: true },
                },
                {
                  id: '00000000-0000-4000-8000-000000000102',
                  conversation_id: CONVERSATION.id,
                  role: 'assistant',
                  content: 'Un rappel publié après la question',
                  created_at: '2026-10-06T09:01:00Z',
                  message_metadata: null,
                },
              ]
            : []),
          ...(state.later
            ? [
                {
                  id: '00000000-0000-4000-8000-000000000103',
                  conversation_id: CONVERSATION.id,
                  role: 'assistant',
                  content: 'Une autre notification',
                  created_at: '2026-10-06T09:02:00Z',
                  message_metadata: null,
                },
              ]
            : []),
        ].reverse();
      const routes = baseRoutes(null, sseDone).map(route => {
        if (route.url === '**/api/v1/agents/hitl/pending')
          return {
            ...route,
            handler: async (r: Route) => {
              pendingReads += 1;
              await r.fulfill({
                status: state.unavailable ? 503 : 200,
                contentType: 'application/json',
                body: JSON.stringify(state.pending ? PENDING_SANDBOX_EGRESS : null),
              });
            },
          };
        if (route.url === '**/api/v1/conversations/me/messages*')
          return {
            ...route,
            handler: async (r: Route) => {
              const messages = rows();
              await r.fulfill({
                status: 200,
                contentType: 'application/json',
                body: JSON.stringify({
                  messages,
                  conversation_id: CONVERSATION.id,
                  total_count: messages.length,
                  has_more: false,
                  next_cursor: null,
                }),
              });
            },
          };
        if (route.url === '**/api/v1/agents/chat/stream')
          return {
            ...route,
            handler: async (r: Route) => {
              const body = r.request().postDataJSON() as {
                hitl_decision?: { message_id?: string; action?: string };
              };
              decisions.push(body.hitl_decision ?? {});
              state.pending = false;
              await r.fulfill({ status: 200, contentType: 'text/event-stream', body: sseDone() });
            },
          };
        return route;
      });
      routes.push({
        url: '**/api/v1/notifications/stream',
        handler: async (route, signal) => {
          if (!(await waitForMockGate(gate, signal))) return;
          await route.fulfill({
            status: 200,
            contentType: 'text/event-stream',
            body: `event: notification\ndata: ${JSON.stringify({ type: 'conversation_updated', conversation_id: CONVERSATION.id })}\n\n`,
          });
        },
      });
      await authenticate();
      await mockApi(routes);
      await page.goto('/fr/dashboard/chat');
      await waitForHydration(page);
      await expect.poll(() => pendingReads).toBeGreaterThan(0);
      await expect(page.locator(DRAFT_CARD)).toHaveCount(0);

      state.pending = true;
      state.arrived = true;
      release();
      const card = page.locator(DRAFT_CARD);
      await expect(card.getByRole('button', { name: 'Autoriser sans les données' })).toBeEnabled();
      await expect(
        page.getByText('Un rappel publié après la question', { exact: true })
      ).toBeAttached();

      state.later = true;
      state.unavailable = true;
      await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
      await expect(page.getByText('Une autre notification', { exact: true })).toBeAttached();
      await expect(card.getByRole('button', { name: 'Autoriser avec les données' })).toBeEnabled();
      await expect(card.getByRole('button', { name: 'Refuser' })).toBeEnabled();
      const accessibility = await new AxeBuilder({ page }).include(DRAFT_CARD).analyze();
      expect(accessibility.violations).toEqual([]);
      await page.screenshot({ path: testInfo.outputPath(`scheduled-egress-${width}.png`) });

      state.unavailable = false;
      const withoutData = card.getByRole('button', { name: 'Autoriser sans les données' });
      await withoutData.focus();
      await withoutData.press('Enter');
      await expect.poll(() => decisions.length).toBe(1);
      expect(decisions[0]).toEqual({
        message_id: PENDING_SANDBOX_EGRESS.message_id,
        action: 'confirm_without_data',
      });
      await expect(card).toHaveCount(0);
    });
  }

  test('names the hosts, the purpose, the data — and sends the second answer verbatim', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    const decisions: Array<{ action?: string }> = [];
    const routes = baseRoutes(PENDING_SANDBOX_EGRESS, sseDone).map(route =>
      route.url === '**/api/v1/agents/chat/stream'
        ? {
            ...route,
            handler: async (r: Route) => {
              const body = (r.request().postDataJSON() ?? {}) as {
                hitl_decision?: { action?: string };
              };
              decisions.push(body.hitl_decision ?? {});
              await r.fulfill({
                status: 200,
                contentType: 'text/event-stream',
                body: sseDone(),
              });
            },
          }
        : route
    );
    await mockApi(routes);

    await page.goto('/fr/dashboard/chat');
    const card = page.locator(DRAFT_CARD);
    await expect(card).toBeVisible();
    await expect(card.getByText('status.example.org')).toBeVisible();
    await expect(card.getByText('api.search.brave.com')).toBeVisible();
    await expect(card.getByText('vérifier si le service répond')).toBeVisible();
    await expect(card.getByText(/4 E-mails/)).toBeVisible();
    await expect(card.getByRole('button', { name: 'Autoriser avec les données' })).toBeEnabled();
    await expect(card.getByRole('button', { name: 'Refuser' })).toBeEnabled();
    // No « Modifier »: the egress question is not an editable draft.
    await expect(card.getByRole('button', { name: 'Modifier' })).toHaveCount(0);

    await card.getByRole('button', { name: 'Autoriser sans les données' }).click();
    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0].action).toBe('confirm_without_data');
    await expect(card).toHaveCount(0);
  });
});

/** Pending send of a mailbox draft (ADR-344): the card shows the draft as the
 * mailbox holds it, and the person confirms, edits or cancels. */
const PENDING_MAILBOX_DRAFT_SEND = {
  message_id: 'hitl_e2e_mailbox_send_1',
  action_requests: [
    {
      type: 'draft_critique',
      draft_type: 'mailbox_draft_send',
      draft_id: 'draft_e2e_mailbox_send',
      draft_content: {
        mailbox_draft_id: 'r-123',
        to: 'Marie Dupont <marie@example.com>',
        cc: '',
        bcc: '',
        subject: 'Réunion de lundi',
        body: 'Je confirme ma présence lundi.',
        quotes_history: false,
        attachments: [],
        digest: 'd'.repeat(64),
      },
      available_actions: [
        { action: 'confirm', label: 'confirm', style: 'primary' },
        { action: 'edit', label: 'edit', style: 'secondary' },
        { action: 'cancel', label: 'cancel', style: 'destructive' },
      ],
      registry_ids: ['draft_e2e_mailbox_send'],
    },
  ],
  draft_id: 'draft_e2e_mailbox_send',
  interrupt_ts: '2026-10-13T10:00:00+00:00',
  generated_question: 'J’envoie ce brouillon à Marie maintenant ?',
};

test.describe('chat HITL mailbox draft send (ADR-344)', () => {
  for (const { width, theme } of [
    { width: 1280, theme: 'light' },
    { width: 1280, theme: 'dark' },
    { width: 390, theme: 'light' },
    { width: 390, theme: 'dark' },
  ] as const) {
    test(`shows the draft and sends the confirmation verbatim at ${width}px ${theme}`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      await prepareTheme(page, theme);
      await authenticate({ theme });
      const decisions: Array<{ message_id?: string; action?: string }> = [];
      const routes = baseRoutes(PENDING_MAILBOX_DRAFT_SEND, sseDone).map(route =>
        route.url === '**/api/v1/agents/chat/stream'
          ? {
              ...route,
              handler: async (r: Route) => {
                const body = (r.request().postDataJSON() ?? {}) as {
                  hitl_decision?: { message_id?: string; action?: string };
                };
                decisions.push(body.hitl_decision ?? {});
                await r.fulfill({ status: 200, contentType: 'text/event-stream', body: sseDone() });
              },
            }
          : route
      );
      await mockApi(routes);

      await page.goto('/fr/dashboard/chat');
      const card = page.locator(DRAFT_CARD);
      await expect(card).toBeVisible();
      await expect(card.getByText('Marie Dupont <marie@example.com>')).toBeVisible();
      await expect(card.getByText('Réunion de lundi')).toBeVisible();
      await expect(card.getByText('Je confirme ma présence lundi.')).toBeVisible();
      await expect(card.getByRole('button', { name: 'Modifier' })).toBeEnabled();
      await expect(card.getByRole('button', { name: 'Annuler' })).toBeEnabled();
      const accessibility = await new AxeBuilder({ page }).include(DRAFT_CARD).analyze();
      expect(accessibility.violations).toEqual([]);
      await page.screenshot({ path: testInfo.outputPath(`mailbox-draft-send-${width}.png`) });

      await card.getByRole('button', { name: 'Confirmer' }).click();
      await expect.poll(() => decisions.length).toBe(1);
      expect(decisions[0]).toEqual({
        message_id: PENDING_MAILBOX_DRAFT_SEND.message_id,
        action: 'confirm',
      });
      await expect(card).toHaveCount(0);
    });
  }
});

/** « Which of these? » (ADR-367): several items the person was shown fit
 * their words — each option is a button, and the click sends its position. */
const PENDING_CHOICE = {
  message_id: 'hitl_e2e_choice_1',
  action_requests: [
    {
      type: 'entity_disambiguation',
      domain: 'email',
      candidates: [
        { index: 1, label: 'Marc Dubois <marc@example.com> · Photos du week-end · mardi' },
        { index: 2, label: 'Marc Dubois <marc@example.com> · Facture du garage · lundi' },
      ],
      reask: false,
      available_actions: [
        { action: 'none', label: 'none', style: 'secondary' },
        { action: 'cancel', label: 'cancel', style: 'destructive' },
      ],
    },
  ],
  interrupt_ts: '2026-10-30T10:00:00+00:00',
};

const CHOICE_CARD = 'section[aria-label="Lequel voulais-tu dire ?"]';

test.describe('chat HITL choice among shown items (ADR-367)', () => {
  for (const width of [1280, 390, 320]) {
    test(`chooses the second e-mail by keyboard at ${width}px`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      const decisions: Array<Record<string, unknown>> = [];
      const routes = baseRoutes(PENDING_CHOICE, sseDone).map(route =>
        route.url === '**/api/v1/agents/chat/stream'
          ? {
              ...route,
              handler: async (r: Route) => {
                const body = (r.request().postDataJSON() ?? {}) as {
                  hitl_decision?: Record<string, unknown>;
                };
                decisions.push(body.hitl_decision ?? {});
                await r.fulfill({ status: 200, contentType: 'text/event-stream', body: sseDone() });
              },
            }
          : route
      );
      await authenticate();
      await mockApi(routes);
      await page.goto('/fr/dashboard/chat');

      const card = page.locator(CHOICE_CARD);
      const options = card.getByRole('group', { name: 'Éléments correspondants' });
      await expect(options.getByRole('button')).toHaveCount(2);
      await expect(card.getByRole('button', { name: 'Aucun de ceux-là' })).toBeVisible();
      await expect(card.getByRole('button', { name: 'Annuler' })).toBeVisible();
      const accessibility = await new AxeBuilder({ page }).include(CHOICE_CARD).analyze();
      expect(accessibility.violations).toEqual([]);
      await page.screenshot({ path: testInfo.outputPath(`choice-${width}.png`) });
      // Native semantics lot 7: the long sender and subject wrap inside the card.
      await expectNoOverflow(page, `choice at ${width}px`);

      const second = options.getByRole('button', { name: /^2\. Marc Dubois/ });
      await second.focus();
      await second.press('Enter');

      await expect.poll(() => decisions.length).toBe(1);
      expect(decisions[0]).toEqual({
        message_id: PENDING_CHOICE.message_id,
        action: 'select',
        selected_index: 2,
      });
      await expect(card).toHaveCount(0);
    });
  }

  test('« none of these » asks for a new lookup', async ({ page, authenticate, mockApi }) => {
    const decisions: Array<Record<string, unknown>> = [];
    const routes = baseRoutes(PENDING_CHOICE, sseDone).map(route =>
      route.url === '**/api/v1/agents/chat/stream'
        ? {
            ...route,
            handler: async (r: Route) => {
              const body = (r.request().postDataJSON() ?? {}) as {
                hitl_decision?: Record<string, unknown>;
              };
              decisions.push(body.hitl_decision ?? {});
              await r.fulfill({ status: 200, contentType: 'text/event-stream', body: sseDone() });
            },
          }
        : route
    );
    await authenticate();
    await mockApi(routes);
    await page.goto('/fr/dashboard/chat');

    await page.locator(CHOICE_CARD).getByRole('button', { name: 'Aucun de ceux-là' }).click();

    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0]).toEqual({ message_id: PENDING_CHOICE.message_id, action: 'none' });
  });

  /** The decisions the stream receives; `answers` says how each send is answered. */
  function choiceRoutes(
    decisions: Array<Record<string, unknown>>,
    answers: Array<'fail' | 'done'>
  ): ReturnType<typeof baseRoutes> {
    return baseRoutes(PENDING_CHOICE, sseDone).map(route =>
      route.url === '**/api/v1/agents/chat/stream'
        ? {
            ...route,
            handler: async (r: Route) => {
              const body = (r.request().postDataJSON() ?? {}) as {
                hitl_decision?: Record<string, unknown>;
              };
              decisions.push(body.hitl_decision ?? {});
              if (answers[decisions.length - 1] === 'fail') {
                await r.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
                return;
              }
              await r.fulfill({ status: 200, contentType: 'text/event-stream', body: sseDone() });
            },
          }
        : route
    );
  }

  /** What holds the keyboard: a tag and a name, never the page itself. */
  async function focused(page: Page): Promise<{ tag: string; name: string }> {
    return page.evaluate(() => {
      const active = document.activeElement;
      return {
        tag: active?.tagName ?? '',
        name: (active?.getAttribute('aria-label') ?? active?.textContent ?? '').trim(),
      };
    });
  }

  test('a double activation sends one decision, and the keyboard outlives the card', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Native semantics lot 7: a choice is sent once, and when the card leaves with the
    // pressed option the keyboard goes on to what follows it, never to the page or a field.
    const decisions: Array<Record<string, unknown>> = [];
    await authenticate();
    await mockApi(choiceRoutes(decisions, ['done', 'done']));
    await page.goto('/fr/dashboard/chat');

    const card = page.locator(CHOICE_CARD);
    const second = card
      .getByRole('group', { name: 'Éléments correspondants' })
      .getByRole('button', { name: /^2\. Marc Dubois/ });
    await second.dblclick();

    await expect(card).toHaveCount(0);
    // Give a second request every chance to leave before counting.
    await page.waitForTimeout(500);
    expect(decisions).toEqual([
      { message_id: PENDING_CHOICE.message_id, action: 'select', selected_index: 2 },
    ]);
    const holder = await focused(page);
    expect(holder.tag).not.toBe('BODY');
    expect(['TEXTAREA', 'INPUT']).not.toContain(holder.tag);
  });

  test('a send that fails re-arms the choice, which then goes through', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Native semantics lot 7: the transport failing used to leave the card submitting
    // forever, its buttons inert and a typed reply unable to resolve it.
    const decisions: Array<Record<string, unknown>> = [];
    await authenticate();
    await mockApi(choiceRoutes(decisions, ['fail', 'done']));
    await page.goto('/fr/dashboard/chat');

    const card = page.locator(CHOICE_CARD);
    const second = card
      .getByRole('group', { name: 'Éléments correspondants' })
      .getByRole('button', { name: /^2\. Marc Dubois/ });
    await second.focus();
    await second.press('Enter');

    await expect.poll(() => decisions.length).toBe(1);
    await expect(second).not.toHaveAttribute('aria-disabled', 'true');
    await expect(second).toBeFocused();

    await second.press('Enter');
    await expect(card).toHaveCount(0);
    expect(decisions).toEqual([
      { message_id: PENDING_CHOICE.message_id, action: 'select', selected_index: 2 },
      { message_id: PENDING_CHOICE.message_id, action: 'select', selected_index: 2 },
    ]);
  });

  test('speaks English to an English reader', async ({ page, authenticate, mockApi }) => {
    const decisions: Array<Record<string, unknown>> = [];
    await authenticate();
    await mockApi(choiceRoutes(decisions, ['done']));
    await page.goto('/en/dashboard/chat');

    const card = page.locator(`section[aria-label="${en.chat.hitl.title.entity_disambiguation}"]`);
    const options = card.getByRole('group', { name: en.chat.hitl.choice.options });
    await expect(options.getByRole('button')).toHaveCount(2);
    await expect(card.getByRole('button', { name: en.chat.hitl.actions.none })).toBeVisible();
    await options.getByRole('button', { name: /^1\. Marc Dubois/ }).click();

    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0]).toEqual({
      message_id: PENDING_CHOICE.message_id,
      action: 'select',
      selected_index: 1,
    });
  });
});
