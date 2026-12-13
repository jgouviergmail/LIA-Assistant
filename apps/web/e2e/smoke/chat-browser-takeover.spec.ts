/**
 * Chat journey — the person takes the wheel of a page the agent handed over (ADR-403), and the
 * task goes on by itself (ADR-059 amendment (k)).
 *
 * Hermetic: the takeover is a PENDING approval card (the mocked GET /agents/hitl/pending — a
 * paused task, never an archived answer); the ticket is mocked; the live view's WebSocket is a
 * routed fake server that shows a frame, records every command and ends the view as the real
 * relay does; the decision's POST /agents/chat/stream is recorded and answered by a bare done.
 * Proves, in a real browser: the card named by what the site needs, its native button; the
 * view's dialog (the frame, a typing field outside every assist, the keys); the person's
 * commands reach the socket (the box's size first, so the page is laid out for it); « I'm
 * done » ANSWERS the card — no message to type — and « Cancel », a page that waits no more
 * and the card's own button stop the task; a hand-back whose answer did not leave is said
 * again from the card, never by reopening the page, and one the page forgot (a reload) is
 * answered from the server's word, never declined; the card opens from the keyboard and
 * Escape gives the focus back; axe on the view; an archived answer's card opens nothing.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { baseRoutes, CONVERSATION, sseDone } from '../fixtures/chat-approval';
import { test, expect, type MockRoute } from '../fixtures';

const SITE = 'example.org';
const TAKEOVER = 't-e2e';
const FRAME = readFileSync(path.join(__dirname, '../fixtures/media/takeover-frame.jpg')).toString(
  'base64'
);
const CARD = {
  takeover_id: TAKEOVER,
  site: SITE,
  reason: 'sign_in',
  expires_at: '2999-01-01T00:00:00+00:00',
};

/** The paused task: a page handed to the person, with the one answer the server publishes. */
const PENDING_TAKEOVER = {
  message_id: 'hitl_e2e_takeover_1',
  action_requests: [
    {
      type: 'draft_critique',
      draft_type: 'browser_takeover',
      draft_id: 'draft_e2e_takeover',
      draft_content: CARD,
      available_actions: [{ action: 'cancel', label: 'cancel', style: 'secondary' }],
      registry_ids: ['draft_e2e_takeover'],
    },
  ],
  draft_id: 'draft_e2e_takeover',
  interrupt_ts: '2026-12-10T10:00:00+00:00',
  generated_question: 'The page asks for your sign-in.',
};

const ticket: MockRoute = {
  url: `**/api/v1/browser/takeovers/${TAKEOVER}/ticket`,
  method: 'POST',
  json: { ticket: 'tk-e2e', site: SITE, reason: 'sign_in', expires_at: '2999-01-01T00:00:00Z' },
};

/** What the chat sent as the person's answer to the card. */
interface Decision {
  message?: string;
  hitl_decision?: { message_id?: string; action?: string };
}

/** The chat's routes with the paused task, every decision recorded; `failing` sends fail first. */
function pausedTask(
  decisions: Decision[],
  extra: MockRoute[] = [ticket],
  failing = 0
): MockRoute[] {
  const stream: MockRoute = {
    url: '**/api/v1/agents/chat/stream',
    method: 'POST',
    handler: async route => {
      decisions.push((route.request().postDataJSON() ?? {}) as Decision);
      if (decisions.length <= failing) {
        await route.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
        return;
      }
      await route.fulfill({ status: 200, contentType: 'text/event-stream', body: sseDone() });
    },
  };
  const others = baseRoutes(PENDING_TAKEOVER, sseDone).filter(
    route => route.url !== '**/api/v1/agents/chat/stream'
  );
  return [...others, ...extra, stream];
}

/** What the fake relay received, command by command. */
type Commands = Record<string, unknown>[];

/** A relay that shows one frame, records every command and ends the view on its last word. */
async function fakeRelay(page: Page): Promise<Commands> {
  const received: Commands = [];
  await page.routeWebSocket('**/api/v1/browser/takeovers/live?ticket=*', socket => {
    socket.send(JSON.stringify({ type: 'frame', data: FRAME, width: 1280, height: 720 }));
    socket.onMessage(message => {
      const command = JSON.parse(String(message)) as Record<string, unknown>;
      received.push(command);
      if (command.type === 'done' || command.type === 'cancelled') {
        socket.send(JSON.stringify({ type: 'ended', outcome: command.type }));
        void socket.close();
      }
    });
  });
  return received;
}

const card = (page: Page) => page.getByRole('region', { name: `${SITE} needs you` });
const takeWheel = (page: Page) => page.getByRole('button', { name: 'Take the wheel' });
const view = (page: Page) => page.getByRole('dialog', { name: new RegExp(`^Live view .+ ${SITE}$`) });

async function openChat(page: Page): Promise<void> {
  await page.goto('/en/dashboard/chat', { waitUntil: 'domcontentloaded' });
  await expect(card(page)).toBeVisible();
}

test.describe('chat browser takeover — a pause of the task (ADR-403)', () => {
  test('the person sees the page, acts on it, and the task goes on with no message to type', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const decisions: Decision[] = [];
    await authenticate();
    await mockApi(pausedTask(decisions));
    const received = await fakeRelay(page);
    await openChat(page);

    // The card says what the site needs — never « a draft to review » — and offers no edit.
    await expect(card(page).getByText('LIA goes on as soon as you are done', { exact: false })).toBeVisible();
    await expect(card(page).getByRole('button', { name: 'Modify' })).toHaveCount(0);

    await takeWheel(page).click();
    const dialog = view(page);
    const frame = dialog.getByRole('button', { name: `Tap the page on ${SITE} where you would click` });
    await expect(frame).toBeVisible();
    await expect(dialog.getByAltText(`The page on ${SITE}, live`)).toBeVisible();

    // The box's size goes first: the page is laid out for the frame it is seen in.
    await expect.poll(() => received.find(command => command.type === 'fit')).toBeTruthy();
    const fit = received.find(command => command.type === 'fit') as { width: number; height: number };
    expect(fit.width).toBeGreaterThan(300);
    expect(fit.height).toBeGreaterThan(100);

    await frame.click({ position: { x: 10, y: 10 } });
    const field = dialog.getByLabel('Text to type');
    // Outside every assist: no dictation, no AI act; the phone's keyboard alters nothing.
    await expect(field).toHaveAttribute('data-selection-assist', 'off');
    await expect(field).toHaveAttribute('autocapitalize', 'none');
    await expect(field).toHaveAttribute('spellcheck', 'false');
    await field.fill('ada');
    await dialog.getByRole('button', { name: 'Type', exact: true }).click();
    await dialog.getByRole('button', { name: 'Enter' }).click();
    await dialog.getByRole('button', { name: "I'm done" }).click();

    await expect(dialog).toBeHidden();
    // The card is answered for the person: the composer stays empty, the task goes on.
    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0].hitl_decision).toMatchObject({
      message_id: PENDING_TAKEOVER.message_id,
      action: 'confirm',
    });
    expect(decisions[0].message).toBe(`Done on ${SITE}, you can go on.`);
    await expect(page.locator('form textarea').first()).toHaveValue('');
    await expect(card(page)).toHaveCount(0);
    const kinds = received.map(command => command.type);
    expect(kinds).toEqual(expect.arrayContaining(['fit', 'tap', 'text', 'key', 'done']));
    const tap = received.find(command => command.type === 'tap') as { x: number; y: number };
    expect(tap.x).toBeGreaterThanOrEqual(0);
    expect(tap.x).toBeLessThanOrEqual(1);
    expect(received).toContainEqual({ type: 'text', text: 'ada' });
    expect(received).toContainEqual({ type: 'done', keep: false });
  });

  test('a hand-back whose answer did not leave is said again from the card, the page never reopened', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // The server saw « done » (it attests the hand-back): the page waits no more, and a
    // ticket would open nothing. Only the answer is owed — the card says it again.
    const decisions: Decision[] = [];
    await authenticate();
    await mockApi(pausedTask(decisions, [ticket], 1));
    await fakeRelay(page);
    await openChat(page);

    await takeWheel(page).click();
    const dialog = view(page);
    await expect(dialog.getByAltText(`The page on ${SITE}, live`)).toBeVisible();
    await dialog.getByRole('button', { name: "I'm done" }).click();
    await expect(dialog).toBeHidden();
    await expect.poll(() => decisions.length).toBe(1); // sent once, and it failed

    const again = card(page).getByRole('button', { name: "I'm done" });
    await expect(again).toBeVisible();
    await expect(takeWheel(page)).toHaveCount(0);
    await again.click();

    await expect.poll(() => decisions.length).toBe(2);
    expect(decisions.map(decision => decision.hitl_decision?.action)).toEqual(['confirm', 'confirm']);
    await expect(card(page)).toHaveCount(0);
  });

  test('« Cancel » in the view lets go and stops the task', async ({ page, authenticate, mockApi }) => {
    const decisions: Decision[] = [];
    await authenticate();
    await mockApi(pausedTask(decisions));
    const received = await fakeRelay(page);
    await openChat(page);

    await takeWheel(page).click();
    const dialog = view(page);
    await expect(dialog.getByAltText(`The page on ${SITE}, live`)).toBeVisible();
    await dialog.getByRole('button', { name: 'Cancel' }).click();

    await expect(dialog).toBeHidden();
    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0].hitl_decision?.action).toBe('cancel');
    await expect(card(page)).toHaveCount(0);
    expect(received).toContainEqual({ type: 'cancelled' });
  });

  test('the card’s own button declines without opening the page', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const decisions: Decision[] = [];
    await authenticate();
    await mockApi(pausedTask(decisions));
    await openChat(page);

    await card(page).getByRole('button', { name: 'Cancel' }).click();

    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0].hitl_decision?.action).toBe('cancel');
    await expect(card(page)).toHaveCount(0);
  });

  test('a page the server no longer holds stops the task instead of leaving a dead card', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const decisions: Decision[] = [];
    await authenticate();
    await mockApi(
      pausedTask(decisions, [{ ...ticket, status: 404, json: { detail: 'Not found' } }])
    );
    await openChat(page);

    await takeWheel(page).click();

    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0].hitl_decision?.action).toBe('cancel');
    await expect(card(page)).toHaveCount(0);
  });

  test('a hand-back the page forgot is answered from the server’s word, never declined', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // A reloaded page knows nothing of the hand-back; the server does — it saw the view end
    // « done » — and says so in place of a ticket: the card answers for the person.
    const decisions: Decision[] = [];
    await authenticate();
    await mockApi(
      pausedTask(decisions, [
        { ...ticket, status: 409, json: { detail: { error_code: 'GIVEN_BACK' } } },
      ])
    );
    await openChat(page);

    await takeWheel(page).click();

    await expect.poll(() => decisions.length).toBe(1);
    expect(decisions[0].hitl_decision).toMatchObject({
      message_id: PENDING_TAKEOVER.message_id,
      action: 'confirm',
    });
    await expect(card(page)).toHaveCount(0);
  });

  test('keyboard: the card opens with Enter, Escape closes, the focus comes back', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const decisions: Decision[] = [];
    await authenticate();
    await mockApi(pausedTask(decisions));
    await fakeRelay(page);
    await openChat(page);

    await takeWheel(page).focus();
    await page.keyboard.press('Enter');
    const dialog = view(page);
    await expect(dialog.getByAltText(`The page on ${SITE}, live`)).toBeVisible();
    await expect(dialog.locator(':focus')).toHaveCount(1); // the focus is inside the view

    const scan = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
    expect(scan.violations.map(violation => violation.id)).toEqual([]);

    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(takeWheel(page)).toBeFocused(); // a closed view leaves the page waiting
    expect(decisions).toEqual([]); // and answers nothing: the task still waits
  });

  test('on a phone the view takes the screen and the page is laid out for it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await authenticate();
    await mockApi(pausedTask([]));
    const received = await fakeRelay(page);
    await openChat(page);

    await takeWheel(page).click();
    const dialog = view(page);
    await expect(dialog.getByAltText(`The page on ${SITE}, live`)).toBeVisible();
    await expect.poll(() => received.find(command => command.type === 'fit')).toBeTruthy();
    const fit = received.find(command => command.type === 'fit') as { width: number; height: number };

    expect(fit.width).toBeLessThanOrEqual(390);
    expect(fit.height).toBeGreaterThan(fit.width); // a phone's page: taller than wide
    const box = await dialog.boundingBox();
    expect(box?.width).toBeGreaterThan(340); // the whole screen, but for its margin
  });

  test('an archived answer’s card names the site and opens nothing', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const archived = {
      id: '00000000-0000-4000-8000-00000000a403',
      role: 'assistant',
      content: 'The page asked for your sign-in.',
      message_metadata: { browser_takeovers: [CARD] },
      created_at: '2026-12-07T10:00:00Z',
      tokens_in: null,
      tokens_out: null,
      tokens_cache: null,
      cost_eur: null,
      google_api_requests: null,
      stt_provider: null,
    };
    const history: MockRoute = {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: [archived],
        conversation_id: CONVERSATION.id,
        total_count: 1,
        has_more: false,
        next_cursor: null,
      },
    };
    const routes = baseRoutes({}, sseDone).filter(
      route => route.url !== '**/api/v1/conversations/me/messages*'
    );
    await authenticate();
    await mockApi([...routes, history]);

    await page.goto('/en/dashboard/chat', { waitUntil: 'domcontentloaded' });

    const old = page.getByTestId('browser-takeover-card');
    await expect(old.getByRole('heading', { name: `${SITE} needs you` })).toBeVisible();
    await expect(old.getByText('This page no longer waits for you.', { exact: false })).toBeVisible();
    await expect(old.getByRole('button')).toHaveCount(0);
  });
});
