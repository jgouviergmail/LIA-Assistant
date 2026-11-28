/**
 * The Theatre as the person reads it: what was prepared stays in sight, the review
 * is read with one's own notes beside it, the acts closing a card never touch, and
 * the two voices of the dialogue leave the card's ground in both themes.
 * Hermetic HTTP: no model, no provider.
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { minimizeCompanion } from '../fixtures/companion';
import { theatreAttempt, theatreWorkspace } from '../fixtures/training';
import { reviewAttempt } from '../fixtures/theatre-review';

test('what was prepared is restated beside the rehearsal, and the header keeps the one creation action', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await minimizeCompanion(page);
  await authenticate();
  const current = theatreAttempt({
    phase: 'preparing',
    started_at: null,
    preparation: { ...theatreAttempt().preparation, resistance: 'firm', opener: 'actor' },
  });
  let state = theatreWorkspace(current);
  const writes: string[] = [];
  page.on('request', request => {
    if (request.method() !== 'GET' && request.url().includes('/training/'))
      writes.push(request.url());
  });
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
      handler: route => route.fulfill({ json: state }),
    },
    { url: `**/api/v1/training/attempts/${current.id}`, json: current },
  ]);
  await page.goto('/en/dashboard/theatre');
  await expect(page.getByRole('button', { name: 'Start rehearsal', exact: true })).toBeVisible();
  // The terms are the preparation form's own labels: a choice reads the same in both places.
  await expect(page.getByRole('term')).toHaveText([
    'Situation',
    "The other person's resistance",
    'Who starts?',
    'Mode',
  ]);
  await expect(page.getByRole('definition')).toHaveText([
    'Set a boundary',
    'Firm',
    'Your counterpart',
    'Written rehearsal',
  ]);

  // With nothing opened the page opens on a new exercise (owner rule 2026-11-18):
  // the one creation action stays in the header and cannot open it again, and a
  // blank exercise has nothing to cancel.
  state = theatreWorkspace();
  await page.goto('/en/dashboard/theatre');
  const header = page.getByRole('button', { name: 'New exercise', exact: true });
  await expect(page.getByLabel('Exercise title', { exact: true })).toBeVisible();
  await expect(header).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Cancel', exact: true })).toHaveCount(0);
  expect(writes).toEqual([]);
});

test('the review is read with the notes beside it, and the acts closing a card never touch', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await minimizeCompanion(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await authenticate({ language: 'fr' });
  const current = reviewAttempt();
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: theatreWorkspace(current) },
    { url: `**/api/v1/training/attempts/${current.id}`, json: current },
    { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
  ]);
  await page.goto('/fr/dashboard/theatre');
  const review = page.getByRole('heading', { level: 2, name: 'Bilan écrit', exact: true });
  const notes = page.getByRole('heading', {
    level: 2,
    name: 'Tes repères personnels',
    exact: true,
  });
  const keep = page.getByRole('button', { name: 'Conserver une sélection', exact: true });
  const mail = page.getByRole('button', { name: 'Préparer un e-mail', exact: true });
  await expect(review).toBeVisible();
  await expect(keep).toBeVisible();

  const box = async (locator: typeof review) => {
    const value = await locator.boundingBox();
    expect(value).not.toBeNull();
    return value!;
  };
  /** Two acts stand apart: side by side with a gap, or one under the other at one width. */
  const expectApart = async () => {
    const [first, second] = [await box(keep), await box(mail)];
    const sideBySide = Math.abs(first.y - second.y) < 1;
    if (sideBySide) expect(second.x - (first.x + first.width)).toBeGreaterThanOrEqual(8);
    else {
      expect(second.y - (first.y + first.height)).toBeGreaterThanOrEqual(8);
      expect(Math.abs(second.x - first.x)).toBeLessThan(1);
    }
    expect(Math.abs(second.width - first.width)).toBeLessThan(1);
    expect(Math.abs(second.height - first.height)).toBeLessThan(1);
  };

  // Wide: the notes open level with the review, to its right.
  let [reviewBox, notesBox] = [await box(review), await box(notes)];
  expect(notesBox.x).toBeGreaterThan(reviewBox.x + 400);
  expect(Math.abs(notesBox.y - reviewBox.y)).toBeLessThan(8);
  await expectApart();
  await page.screenshot({ path: testInfo.outputPath('review-wide.png'), fullPage: true });

  // The same workspace opens in a panel of the World. There the window is wide
  // and the host is not: the layout follows the host, so the notes go under.
  const host = await page.addStyleTag({
    content: 'section[aria-label="Théâtre"] { max-width: 40rem; }',
  });
  [reviewBox, notesBox] = [await box(review), await box(notes)];
  expect(Math.abs(notesBox.x - reviewBox.x)).toBeLessThan(1);
  expect(notesBox.y).toBeGreaterThan(reviewBox.y + 100);
  await expectApart();
  await host.evaluate(style => style.parentNode?.removeChild(style));

  // Narrow: one column, in reading order — the review, then the notes, then what is kept.
  await page.setViewportSize({ width: 390, height: 844 });
  [reviewBox, notesBox] = [await box(review), await box(notes)];
  expect(Math.abs(notesBox.x - reviewBox.x)).toBeLessThan(1);
  expect(notesBox.y).toBeGreaterThan(reviewBox.y);
  expect((await box(keep)).y).toBeGreaterThan(notesBox.y);
  await expectApart();
  await page.setViewportSize({ width: 320, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await expectApart();
});

for (const scheme of ['light', 'dark'] as const) {
  test(`the two voices of the dialogue leave the card's ground in ${scheme}`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    // The theme is the app's own choice (next-themes, `theme` in local storage).
    await page.addInitScript(theme => localStorage.setItem('theme', theme), scheme);
    await minimizeCompanion(page);
    await authenticate({ language: 'fr' });
    const current = theatreAttempt({ evidence: reviewAttempt().evidence });
    await mockApi([
      idleNotificationStream,
      { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: theatreWorkspace(current) },
      { url: `**/api/v1/training/attempts/${current.id}`, json: current },
    ]);
    await page.goto('/fr/dashboard/theatre');
    const turns = page
      .getByRole('list', { name: 'Dialogue de répétition', exact: true })
      .getByRole('listitem');
    await expect(turns).toHaveCount(3);
    const person = turns.nth(0);
    const actor = turns.nth(1);
    await expect(person).toContainText('Toi');
    await expect(actor).toContainText('Interlocuteur simulé');

    const ground = (locator: typeof person) =>
      locator.evaluate(element => getComputedStyle(element).backgroundColor);
    const tokens = await page.evaluate(() => {
      const probe = (className: string) => {
        const element = document.createElement('div');
        element.className = className;
        document.body.appendChild(element);
        const color = getComputedStyle(element).backgroundColor;
        element.remove();
        return color;
      };
      return { background: probe('bg-background'), card: probe('bg-card') };
    });
    expect(tokens.card).not.toBe(tokens.background);
    // The dialogue sits on a card: the person's words take the page background…
    expect(await ground(person)).toBe(tokens.background);
    // …and the counterpart's a tint of its own, neither the card nor the person's.
    const tint = await ground(actor);
    expect(tint).not.toBe(tokens.card);
    expect(tint).not.toBe(tokens.background);
    expect(tint).not.toBe('rgba(0, 0, 0, 0)');
    // As in the chat, the person stands on the left and the other voice on the right.
    const [personBox, actorBox] = [await person.boundingBox(), await actor.boundingBox()];
    expect(personBox).not.toBeNull();
    expect(actorBox).not.toBeNull();
    expect(actorBox!.x).toBeGreaterThan(personBox!.x);
    await page.screenshot({
      path: testInfo.outputPath(`dialogue-grounds-${scheme}.png`),
      fullPage: true,
    });
  });
}

for (const scheme of ['light', 'dark'] as const) {
  test(`the exercise and the rehearsal stand on panels of their own, grounds alternating, in ${scheme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // The theme is the app's own choice (next-themes, `theme` in local storage).
    await page.addInitScript(theme => localStorage.setItem('theme', theme), scheme);
    await minimizeCompanion(page);
    await page.setViewportSize({ width: 1280, height: 1000 });
    await authenticate();
    await mockApi([
      idleNotificationStream,
      { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: theatreWorkspace() },
    ]);
    await page.goto('/en/dashboard/theatre');
    const exercise = page.getByRole('group', { name: 'The exercise', exact: true });
    const rehearsal = page.getByRole('group', { name: 'Your rehearsal', exact: true });
    await expect(exercise).toBeVisible();
    await expect(rehearsal).toBeVisible();
    const tokens = await page.evaluate(() => {
      const probe = (className: string) => {
        const element = document.createElement('div');
        element.className = className;
        document.body.appendChild(element);
        const color = getComputedStyle(element).backgroundColor;
        element.remove();
        return color;
      };
      return { background: probe('bg-background'), card: probe('bg-card') };
    });
    expect(tokens.card).not.toBe(tokens.background);
    for (const group of [exercise, rehearsal]) {
      const grounds = await group.evaluate(fieldset => ({
        // The card the panel stands in: its nearest ancestor painted as a card.
        form: getComputedStyle(fieldset.parentElement!.parentElement!.closest('.bg-card')!)
          .backgroundColor,
        panel: getComputedStyle(fieldset.parentElement!).backgroundColor,
        fields: Array.from(fieldset.querySelectorAll('input, select, textarea')).map(
          field => getComputedStyle(field).backgroundColor
        ),
        icons: Array.from(fieldset.querySelectorAll('label')).map(
          label => label.firstElementChild?.tagName.toLowerCase() ?? ''
        ),
      }));
      // The card holds a panel on the page's ground, whose fields return to the card's.
      expect(grounds.form).toBe(tokens.card);
      expect(grounds.panel).toBe(tokens.background);
      expect(grounds.fields.length).toBeGreaterThan(0);
      for (const field of grounds.fields) expect(field).toBe(tokens.card);
      // Every field's title carries its icon.
      expect(grounds.icons.length).toBeGreaterThan(0);
      for (const icon of grounds.icons) expect(['svg', 'span']).toContain(icon);
    }
  });
}
