/**
 * The contract and the order of a ticket, in a real browser (ADR-276 amendment
 * 2026-11-25).
 *
 * A ticket may say when it is done (« Terminé quand… ») and what it comes
 * after. What only a laid-out, hit-tested page can prove — each case measures
 * it rather than reads it off a class:
 *
 * 1. **The last check is read point by point**, a word beside each mark: a
 *    status is never told by its colour alone.
 * 2. **The contract is the owner's field.** Leaving it rewritten asks the
 *    server for the new points; leaving it untouched asks nothing.
 * 3. **The order is searched, never listed**, and the write replaces the WHOLE
 *    list: adding a ticket asks for the list plus that one, removing one for
 *    the list without it. With the pointer and with the keyboard.
 * 4. **A ticket is born in its order**: the creation form sends the contract,
 *    the owner's choice and the tickets it comes after in ONE request — a
 *    second one would leave LIA a window to take it first.
 * 5. **A holder reads and is offered no control the service would refuse**; a
 *    ticket out of their sight is counted, never named.
 * 6. **At the published bound the search gives way to the sentence that says
 *    why** (ADR-184).
 * 7. **A gesture never leaves the keyboard on the page**: choosing a ticket
 *    ends its search (no « none matches » answered to a success) and the focus
 *    goes to the search, or to the sentence that says the list is full; taking
 *    one out hands it to the search.
 * 8. **On a phone the panel holds in the screen** (390 and 360 px): nothing
 *    scrolls sideways, and no field is small enough for iOS to zoom into.
 *
 * The oracle for every write is what is ASKED of the server.
 */
import type { Page, Route } from '@playwright/test';

import { scanPage } from '../a11y/scan';
import { test, expect, waitForHydration, type MockRoute } from '../fixtures';
import { lanesOfPlainBoard } from '../fixtures/workboard-world';
import { expectNoZoomOnFocus } from './phone-lines';

/** The id the auth fixture signs in with. */
const ME = '00000000-0000-4000-8000-000000000001';
const MARIE = '00000000-0000-4000-8000-0000000000a1';

const CARD = '[data-testid="ticket-card"]';
const STATUSES = ['idea', 'todo', 'in_progress', 'waiting', 'confirming', 'validating', 'done'];
const MAX_AFTER = 2;

interface Ticket {
  id: string;
  owner_user_id: string;
  title: string;
  status: string;
  done_when: string | null;
  close_when_met: boolean;
  [field: string]: unknown;
}

const idOf = (index: number) => `8f0e1d2c-2929-4000-8000-${String(index).padStart(12, '0')}`;

function ticket(index: number, over: Partial<Ticket>): Ticket {
  return {
    id: idOf(index),
    owner_user_id: ME,
    parent_id: null,
    category_id: null,
    title: `Ticket ${index}`,
    description: null,
    done_when: null,
    close_when_met: false,
    contract_verdict: null,
    status: 'todo',
    priority: 'medium',
    start_at: null,
    due_at: null,
    assignee_kind: 'lia',
    assignee_user_id: null,
    effective_assignee_id: ME,
    position: index,
    follow_owner: false,
    follow_assignee: false,
    created_by: 'user',
    execution_mode: 'react',
    status_changed_at: '2026-11-20T10:00:00Z',
    run_count: 0,
    run_claimed_at: null,
    last_run_at: null,
    last_run_outcome: null,
    last_run_error: null,
    last_run_tokens_in: null,
    last_run_tokens_out: null,
    last_run_tokens_cache: null,
    last_run_google_requests: null,
    last_run_cost_eur: null,
    total_tokens_in: 0,
    total_tokens_out: 0,
    total_tokens_cache: 0,
    total_google_requests: 0,
    total_cost_eur: 0,
    created_at: '2026-11-20T10:00:00Z',
    updated_at: '2026-11-20T10:00:00Z',
    ...over,
  };
}

/** A check that found one point kept and one missing, with a pass left. */
const RETRY_VERDICT = {
  outcome: 'retry',
  criteria: [
    { text: 'Le rapport est envoyé à Marie', status: 'met', evidence: 'Envoyé à 10 h 02' },
    { text: 'Marie a confirmé la réception', status: 'missing', evidence: '' },
  ],
  question: '',
  reason: null,
  passes: 1,
};

/**
 * A board the mocks keep in memory, answering like the service: the order is a
 * list per ticket, replaced whole; a ticket out of the reader's sight is
 * counted, never named.
 */
function boardWorld(tickets: Ticket[], after: Record<string, string[]> = {}, hidden = 0) {
  const world = {
    tickets,
    after,
    /** Every body asked of `PATCH /tickets/{id}`, in order. */
    patches: [] as Record<string, unknown>[],
    /** Every body asked of `POST /tickets`, in order. */
    creations: [] as Record<string, unknown>[],
    /** The `q` of every board read that carried one — the order's searches. */
    searches: [] as string[],
  };
  const json = (route: Route, body: unknown, status = 200) =>
    route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  const ticketId = (route: Route) =>
    /\/([0-9a-f-]{36})$/.exec(new URL(route.request().url()).pathname)?.[1] ?? '';
  const named = (id: string) => {
    const row = world.tickets.find(candidate => candidate.id === id);
    return row ? [{ id: row.id, title: row.title, status: row.status }] : [];
  };
  const waitingOn = () => {
    const counts: Record<string, number> = {};
    for (const [id, before] of Object.entries(world.after)) {
      const open = before.filter(
        other => world.tickets.find(row => row.id === other)?.status !== 'done'
      ).length;
      if (open > 0) counts[id] = open;
    }
    return counts;
  };
  const countsOf = (rows: Ticket[]) => {
    const counts: Record<string, number> = {};
    for (const status of STATUSES) counts[status] = 0;
    for (const row of rows) counts[row.status] = (counts[row.status] ?? 0) + 1;
    return counts;
  };
  const boardPage = (rows: Ticket[]) => ({
    tickets: rows,
    total: rows.length,
    counts_by_status: countsOf(rows),
    lanes: lanesOfPlainBoard(countsOf(rows)),
    waiting_on: waitingOn(),
    done_when_max_chars: 1500,
    contract_max_criteria: 10,
    contract_max_passes: 2,
    max_after: MAX_AFTER,
  });

  const routes: MockRoute[] = [
    { url: '**/api/v1/notifications/hub-counts', json: { workboard: 0 } },
    { url: '**/api/v1/peers/connections', json: [] },
    {
      url: /\/api\/v1\/workboard\/tickets(\?.*)?$/,
      method: 'GET',
      handler: route => {
        const asked = new URL(route.request().url()).searchParams.get('q');
        if (asked === null) return json(route, boardPage(world.tickets));
        world.searches.push(asked);
        return json(
          route,
          boardPage(
            world.tickets.filter(row => row.title.toLowerCase().includes(asked.toLowerCase()))
          )
        );
      },
    },
    {
      url: /\/api\/v1\/workboard\/tickets$/,
      method: 'POST',
      handler: route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        world.creations.push(body);
        const created = ticket(world.tickets.length + 1, {
          title: String(body.title),
          done_when: typeof body.done_when === 'string' ? body.done_when : null,
          close_when_met: body.close_when_met === true,
        });
        world.tickets.push(created);
        if (Array.isArray(body.after)) world.after[created.id] = body.after.map(String);
        return json(route, created, 201);
      },
    },
    {
      url: /\/api\/v1\/workboard\/summary$/,
      method: 'GET',
      handler: route =>
        json(route, {
          total: world.tickets.length,
          counts_by_status: countsOf(world.tickets),
          overdue: 0,
          held_by_lia: world.tickets.length,
          held_by_me: 0,
          needs_me: 0,
          owned: world.tickets.filter(row => row.owner_user_id === ME).length,
          max_tickets: 200,
          max_runs_per_ticket: 10,
          runs_total: 0,
          tokens_in: 0,
          tokens_out: 0,
          tokens_cache: 0,
          google_requests: 0,
          cost_eur: 0,
          lanes: lanesOfPlainBoard(countsOf(world.tickets)),
        }),
    },
    {
      url: /\/api\/v1\/workboard\/tickets\/[0-9a-f-]{36}$/,
      method: 'PATCH',
      handler: route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        world.patches.push(body);
        const row = world.tickets.find(candidate => candidate.id === ticketId(route));
        if (!row) return json(route, { detail: 'workboard_not_found' }, 404);
        if (typeof body.done_when === 'string') {
          row.done_when = body.done_when || null;
          row.contract_verdict = null;
        }
        if (typeof body.close_when_met === 'boolean') row.close_when_met = body.close_when_met;
        if (Array.isArray(body.after)) world.after[row.id] = body.after.map(String);
        return json(route, row);
      },
    },
    {
      url: /\/api\/v1\/workboard\/tickets\/[0-9a-f-]{36}$/,
      method: 'GET',
      handler: route => {
        const id = ticketId(route);
        const then = Object.entries(world.after)
          .filter(([, before]) => before.includes(id))
          .flatMap(([following]) => named(following));
        return json(route, {
          ticket: world.tickets.find(candidate => candidate.id === id),
          children: [],
          comments: [],
          events: [],
          links: {
            after: (world.after[id] ?? []).flatMap(named),
            after_hidden: hidden,
            then,
            then_more: 0,
            then_hidden: 0,
            max_after: MAX_AFTER,
          },
        });
      },
    },
  ];
  return { world, routes };
}

/** The page's own width never exceeds the screen: nothing scrolls sideways. */
async function expectNoSidewaysScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  expect(overflow, 'the page scrolls sideways').toBeLessThanOrEqual(0);
}

/** Every block of the open panel lies inside the screen. */
async function expectPanelInsideTheScreen(page: Page): Promise<void> {
  const outside = await page.getByRole('dialog').evaluate(dialog => {
    const width = document.documentElement.clientWidth;
    return [...dialog.querySelectorAll<HTMLElement>('p, li, label, textarea, input, button')]
      .filter(node => node.offsetParent !== null)
      .map(node => ({ node, box: node.getBoundingClientRect() }))
      .filter(({ box }) => box.width > 0 && (box.right > width + 1 || box.left < -1))
      .map(({ node }) => `${node.tagName} ${node.textContent?.slice(0, 30) ?? ''}`);
  });
  expect(outside, 'blocks drawn outside the screen').toEqual([]);
}

async function openTicket(page: Page, title: string): Promise<void> {
  await page.goto('/fr/dashboard/workboard');
  await waitForHydration(page, CARD);
  await page.getByRole('button', { name: title, exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
}

test.describe('the contract of a ticket', () => {
  test('reads the last check point by point, a word beside each mark', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ language: 'fr' });
    const report = ticket(1, {
      title: 'Envoyer le rapport',
      done_when: 'Le rapport est envoyé à Marie\nMarie a confirmé la réception',
      contract_verdict: RETRY_VERDICT,
    });
    const { routes } = boardWorld([report]);
    await mockApi(routes);

    await openTicket(page, 'Envoyer le rapport');
    const panel = page.getByRole('dialog');

    // The owner's own words, in the field they are written in.
    await expect(panel.getByLabel('Les points à tenir, un par ligne')).toHaveValue(
      'Le rapport est envoyé à Marie\nMarie a confirmé la réception'
    );
    // The decision, then each point with its status said in WORDS and its proof.
    await expect(panel.getByText('1/2 tenus : LIA reprend (passe automatique 1).')).toBeVisible();
    const points = panel.getByRole('list', { name: 'Dernière vérification' }).getByRole('listitem');
    await expect(points).toHaveCount(2);
    await expect(points.nth(0)).toContainText('Le rapport est envoyé à Marie');
    await expect(points.nth(0)).toContainText('Tenu');
    await expect(points.nth(0)).toContainText('Envoyé à 10 h 02');
    await expect(points.nth(1)).toContainText('Manquant');

    const { blocking, summary } = await scanPage(page, testInfo, 'workboard-contract-panel');
    expect(blocking, summary).toHaveLength(0);
  });

  test('asks the server for the points only when they were rewritten', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    const report = ticket(1, { title: 'Envoyer le rapport', done_when: 'Le rapport est envoyé' });
    const { world, routes } = boardWorld([report]);
    await mockApi(routes);

    await openTicket(page, 'Envoyer le rapport');
    const panel = page.getByRole('dialog');
    const field = panel.getByLabel('Les points à tenir, un par ligne');

    // Passing through the field writes nothing.
    await field.focus();
    await page.keyboard.press('Tab');
    expect(world.patches).toEqual([]);

    await field.fill('Le rapport est envoyé\nLa réunion est dans mon agenda');
    await page.keyboard.press('Tab');
    await expect.poll(() => world.patches.length).toBe(1);
    expect(world.patches[0]).toEqual({
      done_when: 'Le rapport est envoyé\nLa réunion est dans mon agenda',
    });

    // The owner's choice for a kept contract is one more write of its own.
    await panel
      .getByRole('switch', { name: 'Clore le ticket quand tous les points sont tenus' })
      .click();
    await expect.poll(() => world.patches.length).toBe(2);
    expect(world.patches[1]).toEqual({ close_when_met: true });
  });
});

test.describe('the order between tickets', () => {
  test('is searched by title, and each change writes the WHOLE list', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    const write = ticket(1, { title: 'Rédiger le rapport' });
    const review = ticket(2, { title: 'Relire le rapport' });
    const send = ticket(3, { title: 'Envoyer le rapport' });
    const { world, routes } = boardWorld([write, review, send], { [send.id]: [write.id] });
    await mockApi(routes);

    await page.goto('/fr/dashboard/workboard');
    await waitForHydration(page, CARD);
    // The card says it waits, with the exact number of open tickets before it.
    await expect(
      page.getByTestId('ticket-card').filter({ hasText: 'Envoyer le rapport' })
    ).toContainText('Après 1 ticket');

    await page.getByRole('button', { name: 'Envoyer le rapport', exact: true }).click();
    const panel = page.getByRole('dialog');
    const before = panel.getByRole('list', { name: 'Vient après' });
    await expect(before.getByRole('listitem')).toHaveCount(1);
    await expect(before).toContainText('Rédiger le rapport');

    // The search offers only what the service would accept: not the ticket
    // itself, not one it already follows.
    await panel.getByRole('searchbox', { name: 'Ajouter un ticket à faire avant' }).fill('rapport');
    const found = panel.getByRole('list', { name: 'Tickets trouvés' });
    await expect(found.getByRole('listitem')).toHaveCount(1);
    expect(world.searches.at(-1)).toBe('rapport');

    await found.getByRole('button', { name: 'Faire venir après Relire le rapport' }).click();
    await expect.poll(() => world.patches.length).toBe(1);
    expect(world.patches[0]).toEqual({ after: [write.id, review.id] });
    await expect(before.getByRole('listitem')).toHaveCount(2);

    // At the published bound the search gives way to the sentence saying why,
    // and the focus goes to it: the row that was clicked is gone.
    await expect(panel.getByRole('searchbox')).toHaveCount(0);
    await expect(
      panel.getByText(`Ce ticket vient déjà après autant de tickets qu'il le peut (${MAX_AFTER}).`)
    ).toBeFocused();

    // Removing one writes the list without it — with the keyboard.
    const remove = panel.getByRole('button', { name: 'Ne plus attendre Rédiger le rapport' });
    await remove.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => world.patches.length).toBe(2);
    expect(world.patches[1]).toEqual({ after: [review.id] });
    await expect(before.getByRole('listitem')).toHaveCount(1);
    // The removed row's button is gone: the keyboard lands on the search.
    await expect(
      panel.getByRole('searchbox', { name: 'Ajouter un ticket à faire avant' })
    ).toBeFocused();
  });

  test('is sent WITH the creation, never after it', async ({ page, authenticate, mockApi }) => {
    await authenticate({ language: 'fr' });
    const write = ticket(1, { title: 'Rédiger le rapport' });
    const { world, routes } = boardWorld([write]);
    await mockApi(routes);

    await page.goto('/fr/dashboard/workboard');
    await waitForHydration(page, CARD);
    await page.getByRole('button', { name: 'Nouveau ticket', exact: true }).first().click();
    const form = page.getByRole('dialog');

    await form.getByLabel('Titre', { exact: true }).fill('Envoyer le rapport');
    // The switch is offered only once there are points to keep.
    await expect(form.getByRole('switch', { name: /Clore le ticket/ })).toHaveCount(0);
    await form.getByLabel('Terminé quand…').fill('Le rapport est envoyé à Marie');
    await form.getByRole('switch', { name: /Clore le ticket/ }).click();
    await form.getByRole('searchbox', { name: 'Ajouter un ticket à faire avant' }).fill('rédiger');
    await form.getByRole('button', { name: 'Faire venir après Rédiger le rapport' }).click();
    await expect(form.getByRole('list', { name: 'Vient après' })).toContainText(
      'Rédiger le rapport'
    );
    // Choosing ends the search: no « none matches » answered to a success, and
    // the next search is ready under the keyboard.
    const next = form.getByRole('searchbox', { name: 'Ajouter un ticket à faire avant' });
    await expect(next).toHaveValue('');
    await expect(next).toBeFocused();
    await expect(form.getByText('Aucun de tes tickets ne correspond.')).toHaveCount(0);

    await form.getByRole('button', { name: 'Nouveau ticket', exact: true }).click();
    await expect.poll(() => world.creations.length).toBe(1);
    expect(world.creations[0]).toMatchObject({
      title: 'Envoyer le rapport',
      done_when: 'Le rapport est envoyé à Marie',
      close_when_met: true,
      after: [write.id],
    });
    // ONE request: the order was no second write.
    expect(world.patches).toEqual([]);
  });

  test('a holder reads the order and is offered no control over it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    const hers = ticket(1, {
      title: 'Préparer le dossier',
      owner_user_id: MARIE,
      assignee_kind: 'human',
      assignee_user_id: ME,
      effective_assignee_id: ME,
      done_when: 'Le dossier est complet',
    });
    const first = ticket(2, {
      title: 'Réunir les pièces',
      owner_user_id: MARIE,
      assignee_kind: 'human',
      assignee_user_id: ME,
      effective_assignee_id: ME,
    });
    const { world, routes } = boardWorld([hers, first], { [hers.id]: [first.id] }, 2);
    await mockApi(routes);

    await openTicket(page, 'Préparer le dossier');
    const panel = page.getByRole('dialog');

    // The contract is read, never edited, by whoever holds the ticket.
    await expect(panel.getByText('Le dossier est complet')).toBeVisible();
    await expect(panel.getByLabel('Les points à tenir, un par ligne')).toHaveCount(0);
    // The ticket in sight is named; the two others are counted, never named.
    await expect(panel.getByRole('list', { name: 'Vient après' })).toContainText(
      'Réunir les pièces'
    );
    await expect(panel.getByText('et 2 autres tickets que tu ne vois pas')).toBeVisible();
    await expect(panel.getByRole('searchbox')).toHaveCount(0);
    await expect(panel.getByRole('button', { name: /Ne plus attendre/ })).toHaveCount(0);
    expect(world.patches).toEqual([]);
  });
});

test.describe('on a phone', () => {
  for (const width of [390, 360]) {
    test(`the contract and the order hold in a ${width} px screen`, async ({
      page,
      authenticate,
      mockApi,
    }, testInfo) => {
      await authenticate({ language: 'fr' });
      const write = ticket(1, {
        title: 'Rédiger le rapport trimestriel détaillé pour le comité de direction',
      });
      const send = ticket(2, {
        title: 'Envoyer le rapport',
        done_when:
          'Le rapport est envoyé à Marie avec toutes ses annexes et le tableau de synthèse\n' +
          'Marie a confirmé la réception',
        contract_verdict: {
          ...RETRY_VERDICT,
          criteria: [
            {
              text: 'Le rapport est envoyé à Marie avec toutes ses annexes et le tableau de synthèse',
              status: 'met',
              evidence:
                'Message envoyé à 10 h 02 avec trois pièces jointes, accusé de réception reçu',
            },
            { text: 'Marie a confirmé la réception', status: 'blocked', evidence: '' },
          ],
          outcome: 'blocked',
          question: 'À quelle adresse dois-je relancer Marie si elle ne répond pas ?',
        },
      });
      const { world, routes } = boardWorld([write, send], { [send.id]: [write.id] });
      await mockApi(routes);
      await page.setViewportSize({ width, height: 800 });

      await page.goto(`/fr/dashboard/workboard/${send.id}`);
      await waitForHydration(page, CARD);
      const panel = page.getByRole('dialog');
      await expect(panel.getByText('LIA a besoin de toi pour terminer.')).toBeVisible();
      await expect(panel.getByText('À quelle adresse dois-je relancer Marie')).toBeVisible();

      await expectNoSidewaysScroll(page);
      await expectPanelInsideTheScreen(page);
      await expectNoZoomOnFocus(page);

      // Under `sm` a row's action lives in its named menu, one tap away.
      await panel
        .getByRole('button', {
          name: 'Actions sur Rédiger le rapport trimestriel détaillé pour le comité de direction',
        })
        .click();
      await page
        .getByRole('menuitem', {
          name: 'Ne plus attendre Rédiger le rapport trimestriel détaillé pour le comité de direction',
        })
        .click();
      await expect.poll(() => world.patches.length).toBe(1);
      expect(world.patches[0]).toEqual({ after: [] });
      await expect(
        panel.getByRole('searchbox', { name: 'Ajouter un ticket à faire avant' })
      ).toBeFocused();
      await expectNoSidewaysScroll(page);

      if (width === 390) {
        const { blocking, summary } = await scanPage(page, testInfo, 'workboard-contract-phone');
        expect(blocking, summary).toHaveLength(0);
      }
    });
  }
});
