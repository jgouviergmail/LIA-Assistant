/**
 * The two built-in lanes of a board, in a real browser (ADR-276 amendment 2026-12-24).
 *
 * « Idées » and « Bugs » are on every board; what is filed there is held by the
 * administration and read by every administrator of the instance. What only a
 * laid-out, hit-tested page can prove — and what each case below measures:
 *
 * 1. **Every board draws them**, after the reader's own lanes, under their
 *    translated names, and says on their header who reads them — on a board
 *    with no category too, where the lane of the rest is then called « Tickets ».
 * 2. **Filing a ticket there says what it means**, where the choice is made: the
 *    form opened from a lane's « + » states the administration as the holder —
 *    a fact, never a list nobody could open — and that its administrators will
 *    read the ticket; what is ASKED of the server names the lane and no holder.
 *    Its author reads the same in the ticket's panel, and takes it out of the
 *    lane in one write.
 * 3. **A gesture that hands a ticket over is asked first**: a card released on a
 *    built-in lane, or a lane chosen in a list, opens a question naming the
 *    ticket and the lane. Refused, nothing is written, the card stays and the
 *    keyboard with it; accepted, it is ONE write, naming the lane and nothing
 *    else. Between the two built-in lanes there is nothing to ask.
 * 4. **An administrator reads every account's reports, each with its author**,
 *    and is offered a holder's controls only: the author's words are not fields.
 * 5. **On a phone nothing scrolls sideways** at 390 px, and the lane is a list
 *    on the card.
 *
 * The oracle for every write is what is asked of the server.
 */
import type { Page } from '@playwright/test';

import { scanPage } from '../a11y/scan';
import { test, expect, waitForHydration } from '../fixtures';
import { CARD, HOME, ME, boardWorld, sensorListening, ticket } from '../fixtures/workboard-world';
import { expectNoZoomOnFocus } from './phone-lines';

/** Another account of the instance, which the reader is not connected to. */
const AUTHOR = '00000000-0000-4000-8000-0000000000b7';
/** A third one, whose name is longer than a card is wide. */
const LONG_AUTHOR = '00000000-0000-4000-8000-0000000000b8';
const LONG_NAME = 'Jean-Baptiste Emmanuel de la Rochefoucauld-Montmorency';

/** A report filed in a built-in lane: held by the administration, followed from both sides. */
function report(index: number, lane: 'ideas' | 'bugs', title: string, owner: string = ME) {
  return ticket(index, {
    title,
    owner_user_id: owner,
    effective_assignee_id: owner,
    feedback_lane: lane,
    assignee_kind: 'admin',
    follow_owner: true,
    follow_assignee: true,
    position: index,
  });
}

/** An ordinary account: a category, a ticket filed nowhere, one report of its own. */
function ordinaryWorld() {
  return boardWorld(
    [
      ticket(1, { title: 'Courses', position: 0 }),
      ticket(2, { title: 'Repeindre le salon', position: 1, category_id: HOME }),
      report(3, 'bugs', 'Le rappel ne sonne pas'),
    ],
    [{ id: HOME, owner_user_id: ME, name: 'Maison', position: 0 }]
  );
}

/** An administrator: their own report, and those two other accounts filed. */
function administratorWorld() {
  return boardWorld(
    [
      ticket(1, { title: 'Courses', position: 0 }),
      report(2, 'bugs', 'Le rappel ne sonne pas'),
      {
        ...report(3, 'bugs', 'La carte ne charge pas', AUTHOR),
        description: 'Elle reste grise sur mon téléphone.',
      },
      report(4, 'ideas', 'Exporter mes tickets', LONG_AUTHOR),
    ],
    [],
    { authors: { [AUTHOR]: 'Marie Curie', [LONG_AUTHOR]: LONG_NAME } }
  );
}

const board = (page: Page) => page.getByRole('group', { name: 'Tableau des tickets, par couloir' });
const lanes = (page: Page) => board(page).getByRole('region');
const lane = (page: Page, key: string) => page.getByTestId(`lane-${key}`);
const cell = (page: Page, key: string, status: string) => page.getByTestId(`cell-${key}-${status}`);
const card = (page: Page, title: string) => page.locator(CARD).filter({ hasText: title });
/** The question a gesture opens before it hands a ticket to the administrators. */
const question = (page: Page) => page.getByRole('alertdialog');

async function open(page: Page) {
  await page.goto('/fr/dashboard/workboard');
  await waitForHydration(page, CARD);
}

/** Drag with the pointer, in steps: the sensor needs travel before it picks a card up. */
async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 12, from.y + 12, { steps: 4 });
  await page.mouse.move(to.x, to.y, { steps: 12 });
  // One more move on the target: the collision is read on pointer movement.
  await page.mouse.move(to.x + 1, to.y + 1);
}

/** Drag a card onto a lane's header and release it there. */
async function dropOnHeader(page: Page, title: string, key: string) {
  await page.getByTestId('lane-board').evaluate(node => node.scrollIntoView({ block: 'start' }));
  const box = await card(page, title).boundingBox();
  const header = await lane(page, key).locator('header').boundingBox();
  if (!box || !header) throw new Error('not drawn');
  await drag(
    page,
    // Its bottom right corner, clear of the title that opens the ticket.
    { x: box.x + box.width - 28, y: box.y + box.height - 10 },
    { x: header.x + header.width / 2, y: header.y + header.height / 2 }
  );
  await page.mouse.up();
}

/** No box of the page is wider than the screen: nothing scrolls sideways. */
async function expectNoSidewaysScroll(page: Page) {
  const overflow = await page.evaluate(() => ({
    page: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    body: document.body.scrollWidth - document.documentElement.clientWidth,
  }));
  expect(overflow.page, 'the page scrolls sideways').toBeLessThanOrEqual(0);
  expect(overflow.body, 'the body is wider than the screen').toBeLessThanOrEqual(0);
}

test.describe('the built-in lanes — from lg up', () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test('draws « Idées » and « Bugs » after the reader’s lanes, and says who reads them', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ordinaryWorld().routes);
    await open(page);

    await expect(lanes(page)).toHaveCount(4);
    await expect(lanes(page).nth(0)).toHaveAccessibleName('Couloir À catégoriser');
    await expect(lanes(page).nth(1)).toHaveAccessibleName('Couloir Maison');
    await expect(lanes(page).nth(2)).toHaveAccessibleName('Couloir Idées');
    await expect(lanes(page).nth(3)).toHaveAccessibleName('Couloir Bugs');

    for (const key of ['ideas', 'bugs']) {
      await expect(lane(page, key).locator('header')).toContainText('Lu par les administrateurs');
    }
    await expect(lane(page, HOME).locator('header')).not.toContainText('administrateurs');
    // The report sits in its lane, and its card says who holds it.
    await expect(cell(page, 'bugs', 'todo')).toContainText('Le rappel ne sonne pas');
    await expect(card(page, 'Le rappel ne sonne pas')).toContainText("L'administration");
    await expect(lane(page, 'unfiled')).not.toContainText('Le rappel ne sonne pas');
    // An empty lane is its header alone.
    await expect(lane(page, 'ideas').locator('[data-testid^="cell-"]')).toHaveCount(0);
  });

  test('draws them on a board with no category, where the rest is called « Tickets »', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(boardWorld([ticket(1, { title: 'Courses' })], []).routes);
    await open(page);

    await expect(lanes(page)).toHaveCount(3);
    await expect(lanes(page).nth(0)).toHaveAccessibleName('Couloir Tickets');
    await expect(lanes(page).nth(1)).toHaveAccessibleName('Couloir Idées');
    await expect(lanes(page).nth(2)).toHaveAccessibleName('Couloir Bugs');
  });

  test('files a ticket from the « + » of a lane: the holder is fixed, the reader is told, one write names the lane', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await page.getByRole('button', { name: 'Nouveau ticket dans Idées' }).click();
    const form = page.getByRole('dialog');
    await expect(form.getByRole('combobox', { name: 'Couloir', exact: true })).toContainText(
      'Idées'
    );
    // The lane decides who holds it: stated, and no list nobody could open.
    await expect(form.getByTestId('wb-holder-fact')).toContainText("L'administration");
    await expect(form.getByRole('combobox', { name: 'Détenu par' })).toHaveCount(0);
    await expect(form.getByRole('note')).toContainText(
      "Les administrateurs de l'instance liront ce ticket"
    );
    // Its author is always told, and LIA never runs it: neither is asked.
    await expect(form.getByRole('switch')).toHaveCount(0);
    await expect(form.getByRole('combobox', { name: "Mode d'exécution" })).toHaveCount(0);

    await form.getByLabel('Titre').fill('Un mode sombre automatique');
    await form.getByRole('button', { name: 'Nouveau ticket', exact: true }).click();

    await expect.poll(() => world.creations.length).toBe(1);
    expect(world.creations[0]).toMatchObject({
      title: 'Un mode sombre automatique',
      feedback_lane: 'ideas',
      follow: true,
    });
    expect(world.creations[0]).not.toHaveProperty('assignee');
    expect(world.creations[0]).not.toHaveProperty('assignee_user_id');
    expect(world.creations[0]).not.toHaveProperty('category_id');
    await expect(cell(page, 'ideas', 'todo')).toContainText('Un mode sombre automatique');
  });

  test('tells its author the lane decides the holder, and takes the ticket out in one write', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await card(page, 'Le rappel ne sonne pas')
      .getByRole('button', { name: 'Le rappel ne sonne pas' })
      .click();
    const panel = page.getByRole('dialog');
    await expect(panel.getByTestId('wb-holder-fact')).toContainText("L'administration");
    await expect(panel).toContainText('Le couloir décide du porteur');
    await expect(panel).toContainText(
      "Les administrateurs de l'instance liront ce ticket, et tu sauras ce qu'il devient."
    );
    // Its words stay its author's to write.
    await expect(panel.getByLabel('Titre')).toHaveValue('Le rappel ne sonne pas');
    // Their follow switch is their own: nothing says it is anybody else's.
    await expect(panel.getByText('Commun à tous les administrateurs')).toHaveCount(0);

    await panel.getByRole('combobox', { name: 'Couloir', exact: true }).click();
    // The lanes of the board, under the names the board gives them.
    await page.getByRole('option', { name: 'À catégoriser', exact: true }).click();
    await expect.poll(() => world.patches.length).toBe(1);
    expect(world.patches[0]).toEqual({ clear_category: true });
    // The ticket is back in its owner's hands: the choice of a holder returns.
    await expect(panel.getByRole('combobox', { name: 'Détenu par' })).toBeVisible();
  });

  test('asks before a drop hands a ticket to the administrators, then files it in one write', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await dropOnHeader(page, 'Courses', 'ideas');

    await expect(question(page)).toContainText('Confier ce ticket aux administrateurs ?');
    await expect(question(page)).toContainText('« Courses » passera dans « Idées ».');
    await expect(question(page)).toContainText('pourront le lire en entier');
    // While it stands nothing is written, and the card has not moved.
    await expect(cell(page, 'unfiled', 'todo')).toContainText('Courses');
    expect(world.moves).toHaveLength(0);

    await question(page).getByRole('button', { name: 'Confier', exact: true }).click();
    await expect.poll(() => world.moves.length).toBe(1);
    expect(world.moves[0]).toEqual({ status: 'todo', position: 0, feedback_lane: 'ideas' });
    await expect(cell(page, 'ideas', 'todo')).toContainText('Courses');
    // The lane decided who holds it: the card says so once the server answered.
    await expect(card(page, 'Courses')).toContainText("L'administration");
  });

  test('keeps the ticket, and the keyboard on it, when the question is refused', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    const mine = card(page, 'Repeindre le salon');
    const said = page.locator('[id^="DndLiveRegion"]');
    /** Pick the card up, one step down to the report of « Bugs », release it. */
    async function dropBelow() {
      await page.keyboard.press('Space');
      await sensorListening(page);
      await page.keyboard.press('ArrowDown');
      await expect(said).toContainText('au-dessus de À faire, couloir Bugs');
      await page.keyboard.press('Space');
    }

    await mine.focus();
    await dropBelow();
    // The safe answer is the one the keyboard lands on.
    await expect(question(page).getByRole('button', { name: 'Annuler' })).toBeFocused();
    // Nothing moved: a screen reader must not have been told that it did.
    await expect(said).not.toContainText('déposé');

    await page.keyboard.press('Escape');
    await expect(question(page)).toHaveCount(0);
    await expect(cell(page, HOME, 'todo')).toContainText('Repeindre le salon');
    await expect(mine).toBeFocused();
    expect(world.moves).toHaveLength(0);

    // Asked again, accepted from the keyboard: the focus follows the card.
    await dropBelow();
    await page.keyboard.press('Tab');
    await expect(question(page).getByRole('button', { name: 'Confier' })).toBeFocused();
    await page.keyboard.press('Enter');
    await expect.poll(() => world.moves.length).toBe(1);
    expect(world.moves[0]).toMatchObject({ status: 'todo', feedback_lane: 'bugs' });
    await expect(cell(page, 'bugs', 'todo')).toContainText('Repeindre le salon');
    await expect(mine).toBeFocused();
  });

  test('asks nothing between the two built-in lanes: the administrators hold it already', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await dropOnHeader(page, 'Le rappel ne sonne pas', 'ideas');

    await expect.poll(() => world.moves.length).toBe(1);
    expect(world.moves[0]).toMatchObject({ status: 'todo', feedback_lane: 'ideas' });
    await expect(question(page)).toHaveCount(0);
    await expect(cell(page, 'ideas', 'todo')).toContainText('Le rappel ne sonne pas');
  });

  test('asks from the ticket’s panel too, and leaves the panel open and usable', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await card(page, 'Courses').getByRole('button', { name: 'Courses', exact: true }).click();
    const panel = page.getByRole('dialog');
    await panel.getByRole('combobox', { name: 'Couloir', exact: true }).click();
    await page.getByRole('option', { name: 'Bugs', exact: true }).click();

    await expect(question(page)).toContainText('« Courses » passera dans « Bugs ».');
    expect(world.patches).toHaveLength(0);
    await question(page).getByRole('button', { name: 'Confier', exact: true }).click();

    await expect.poll(() => world.patches.length).toBe(1);
    expect(world.patches[0]).toEqual({ feedback_lane: 'bugs' });
    // The panel read the ticket again, and still answers the pointer.
    await expect(panel.getByTestId('wb-holder-fact')).toContainText("L'administration");
    await panel.getByRole('button', { name: 'Fermer', exact: true }).first().click();
    await expect(panel).toHaveCount(0);
  });

  test('narrows the board to a built-in lane, and asks the server for it', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await page.getByRole('combobox', { name: 'Couloir', exact: true }).click();
    await page.getByRole('option', { name: 'Bugs', exact: true }).click();

    await expect.poll(() => world.reads.at(-1)).toContain('feedback_lane=bugs');
  });

  test('lists the built-in lanes in the categories dialog, with nothing to change', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ordinaryWorld().routes);
    await open(page);

    await page.getByRole('button', { name: 'Catégories', exact: true }).click();
    const builtIn = page.getByTestId('built-in-lanes');
    await expect(builtIn).toContainText('Idées');
    await expect(builtIn).toContainText('Bugs');
    await expect(builtIn).toContainText('ils ne se renomment pas et ne se suppriment pas');
    await expect(builtIn.getByRole('textbox')).toHaveCount(0);
    await expect(builtIn.getByRole('button')).toHaveCount(0);
  });

  test('shows an administrator every account’s report with its author, and a holder’s controls only', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = administratorWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await expect(cell(page, 'bugs', 'todo').locator(CARD)).toHaveCount(2);
    const theirs = card(page, 'La carte ne charge pas');
    await expect(theirs).toContainText("L'administration");
    // Whose report it is, DRAWN and whole: a card is ~208 px wide, and beside
    // « L'administration » the name was squeezed to nothing — in the page's
    // text, on no screen. Only a laid-out card can tell.
    for (const [title, name] of [
      ['La carte ne charge pas', 'Marie Curie'],
      // Longer than the card is wide: it wraps, and is still whole.
      ['Exporter mes tickets', LONG_NAME],
    ]) {
      const author = card(page, title).getByText(`De ${name}`);
      await expect(author).toBeVisible();
      expect(
        await author.evaluate(node => node.scrollWidth - node.clientWidth),
        `the name of ${name} is clipped`
      ).toBeLessThanOrEqual(1);
    }
    // Their own report names nobody: it is theirs.
    await expect(card(page, 'Le rappel ne sonne pas')).not.toContainText('De ');

    await theirs.getByRole('button', { name: 'La carte ne charge pas' }).click();
    const panel = page.getByRole('dialog');
    await expect(panel).toContainText('Ticket de Marie Curie, confié à l');
    await expect(panel).toContainText('Elle reste grise sur mon téléphone.');
    // The author's words are words, never fields; nothing deletes their ticket.
    await expect(panel.getByLabel('Titre')).toHaveCount(0);
    await expect(panel.getByRole('button', { name: 'Supprimer', exact: true })).toHaveCount(0);
    await expect(panel.getByTestId('wb-holder-fact')).toContainText("L'administration");
    // The administration's ONE switch: on from the filing, and it says it is
    // every administrator's — whoever switches it off silences them all.
    const follow = panel.getByRole('switch', { name: "Notifier l'avancement dans le chat" });
    await expect(follow).toBeChecked();
    await expect(follow).toHaveAccessibleDescription(
      'Commun à tous les administrateurs : le couper le coupe pour tous.'
    );

    // A holder's right: the column.
    await panel.getByRole('combobox', { name: 'Colonne' }).click();
    await page.getByRole('option', { name: 'En cours', exact: true }).click();
    await expect.poll(() => world.patches.length).toBe(1);
    expect(world.patches[0]).toEqual({ status: 'in_progress' });
  });

  test('has no blocking accessibility violation', async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ language: 'fr' });
    await mockApi(administratorWorld().routes);
    await open(page);

    const { blocking, summary } = await scanPage(page, testInfo, 'workboard-feedback-lanes');
    expect(blocking, summary).toHaveLength(0);
  });
});

test.describe('the built-in lanes — on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test('never scrolls sideways at 390 px, and files a ticket from the list on its card', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const { world, routes } = ordinaryWorld();
    await authenticate({ language: 'fr' });
    await mockApi(routes);
    await open(page);

    await expectNoSidewaysScroll(page);
    // One column, grouped by lane: the two built-in lanes close the list.
    await expect(lanes(page)).toHaveCount(4);
    await expect(lane(page, 'bugs').locator('header')).toContainText('Lu par les administrateurs');

    const list = page.getByRole('combobox', { name: 'Couloir de Courses' });
    await expectNoZoomOnFocus(page);
    await list.click();
    await page.getByRole('option', { name: 'Bugs', exact: true }).click();

    // Asked first, inside the screen; refused, the list says what it said.
    await expect(question(page)).toContainText('« Courses » passera dans « Bugs ».');
    await expectNoSidewaysScroll(page);
    await question(page).getByRole('button', { name: 'Annuler' }).tap();
    await expect(question(page)).toHaveCount(0);
    await expect(list).toContainText('À catégoriser');
    expect(world.patches).toHaveLength(0);

    await list.click();
    await page.getByRole('option', { name: 'Bugs', exact: true }).click();
    await question(page).getByRole('button', { name: 'Confier', exact: true }).tap();
    await expect.poll(() => world.patches.length).toBe(1);
    expect(world.patches[0]).toEqual({ feedback_lane: 'bugs' });
    await expect(lane(page, 'bugs')).toContainText('Courses');
    await expectNoSidewaysScroll(page);
  });

  test('keeps the creation form inside the screen, with the note under the lane', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr' });
    await mockApi(ordinaryWorld().routes);
    await open(page);

    await page.getByRole('button', { name: 'Nouveau ticket dans Bugs' }).click();
    const form = page.getByRole('dialog');
    await expect(form.getByRole('note')).toBeVisible();
    await expectNoSidewaysScroll(page);
    const box = await form.boundingBox();
    expect(box && box.x >= 0 && box.x + box.width <= 390, 'the form is wider than the screen').toBe(
      true
    );
  });
});
