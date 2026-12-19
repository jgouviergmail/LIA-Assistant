/**
 * The Focus session as the person meets it: the time stands on a ring read on a
 * phone's first screen, the page keeps its one creation action in its header and
 * a common duration is one tap. No write and no model call.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import {
  focusWorkspace as workspace,
  activeFocusInterval as activeInterval,
} from '../fixtures/focus-session';
import { suiteIso, suiteNow } from '../fixtures/clock';

test('the header keeps the one creation action, and a common duration is one tap', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace();
  const writes: string[] = [];
  page.on('request', request => {
    if (request.method() !== 'GET' && request.url().includes('/focus')) writes.push(request.url());
  });
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/focus(?:\?.*)?$/, json: state },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
  ]);
  await page.goto('/en/dashboard/focus');
  // With no session under way the page opens on a new preparation (owner rule
  // 2026-11-18): the one creation action stays in the header and cannot open it again.
  const create = page.getByRole('main').getByRole('button', { name: /prepare|session/i });
  await expect(create).toContainText(['Prepare a new session']);
  const header = page.getByRole('button', { name: 'Prepare a new session', exact: true });
  await expect(page.getByLabel('Session title', { exact: true })).toBeVisible();
  await expect(header).toBeDisabled();

  const duration = page.getByLabel('Focus time (minutes)', { exact: true });
  const presets = page.getByRole('group', { name: 'Common durations', exact: true });
  await expect(presets.getByRole('button')).toHaveText(['15 min', '25 min', '45 min', '60 min']);
  await expect(presets.getByRole('button', { pressed: true })).toHaveText('25 min');
  await presets.getByRole('button', { name: '45 min', exact: true }).click();
  await expect(duration).toHaveValue('45');
  await expect(presets.getByRole('button', { pressed: true })).toHaveText('45 min');
  // A length typed by hand is nobody's preset.
  await duration.fill('35');
  await expect(presets.getByRole('button', { pressed: true })).toHaveCount(0);
  await presets.getByRole('button', { name: '15 min', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(duration).toHaveValue('15');

  // A blank preparation has nothing to cancel.
  await expect(page.getByRole('button', { name: 'Cancel preparation', exact: true })).toHaveCount(
    0
  );
  await expect(header).toBeDisabled();
  expect(writes).toEqual([]);
});

test('the server bounds decide which common durations are offered', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace({ duration_min: 1200, duration_max: 3000, duration_default: 1800 });
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/focus(?:\?.*)?$/, json: state },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
  ]);
  await page.goto('/en/dashboard/focus');
  const presets = page.getByRole('group', { name: 'Common durations', exact: true });
  await expect(presets.getByRole('button')).toHaveText(['25 min', '45 min']);
  // The default the server published is none of them: nothing is pressed.
  await expect(page.getByLabel('Focus time (minutes)', { exact: true })).toHaveValue('30');
  await expect(presets.getByRole('button', { pressed: true })).toHaveCount(0);
});

test('a running clock stands on its ring within a phone first screen, accessibly in both themes', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate();
  const now = suiteNow();
  const state = workspace();
  const current = activeInterval(now);
  state.current = current;
  state.intervals = [current];
  state.history_total = 1;
  await mockApi([
    idleNotificationStream,
    {
      url: /\/api\/v1\/focus(?:\?.*)?$/,
      handler: route => route.fulfill({ json: { ...state, server_now: suiteIso() } }),
    },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
  ]);
  await page.goto('/en/dashboard/focus');
  const timer = page.getByRole('timer', { name: 'Time remaining', exact: true });
  await expect(timer).toHaveText(/^\d\d:\d\d$/);
  // The ring is a picture of that figure: hidden from the ear, and lit for the
  // time left over the time planned. Read from the figure itself, so a slow first
  // load moves both together and never the oracle.
  const dial = page.getByTestId('focus-dial');
  await expect(dial).toHaveAttribute('aria-hidden', 'true');
  const [minutes, seconds] = (await timer.innerText()).split(':').map(Number);
  const remaining = minutes * 60 + seconds;
  expect(remaining).toBeGreaterThan(0);
  expect(remaining).toBeLessThanOrEqual(1200);
  const share = Number(await dial.getAttribute('data-share'));
  // One second of drift between the two reads is 0.0007 of a 25-minute plan.
  expect(Math.abs(share - remaining / current.duration_seconds)).toBeLessThan(0.005);
  // The person came for the clock: it is whole on the first screen of a phone.
  const box = await timer.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.y).toBeGreaterThan(0);
  expect(box!.y + box!.height).toBeLessThanOrEqual(844);
  // A session is under way: the creation action stays in the header and cannot act.
  await expect(
    page.getByRole('button', { name: 'Prepare a new session', exact: true })
  ).toBeDisabled();
  await expect(page.getByRole('button', { name: 'I’m done for now', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Pause session', exact: true })).toBeVisible();

  for (const dark of [false, true]) {
    await page.evaluate(value => document.documentElement.classList.toggle('dark', value), dark);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: testInfo.outputPath(`focus-active-phone-${dark ? 'dark' : 'light'}.png`),
      fullPage: true,
    });
  }
  // Reflow: the ring and its actions hold in 320 CSS px with no sideways scroll.
  await page.setViewportSize({ width: 320, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await expect(timer).toBeVisible();

  // From the card's own width up, the help stands beside the clock, not under it.
  await page.setViewportSize({ width: 1440, height: 1000 });
  const session = await page
    .getByRole('heading', { level: 2, name: 'Time to make progress', exact: true })
    .boundingBox();
  const help = await page
    .getByRole('heading', { level: 2, name: 'Optional help from LIA', exact: true })
    .boundingBox();
  expect(session).not.toBeNull();
  expect(help).not.toBeNull();
  expect(help!.x).toBeGreaterThan(session!.x + 400);
  expect(Math.abs(help!.y - session!.y)).toBeLessThan(8);

  // The same workspace opens in a panel of the World. There the window is wide
  // and the host is not: the layout follows the host, so the help goes under.
  await page.addStyleTag({ content: 'section[aria-label="Focus"] { max-width: 40rem; }' });
  const hostedSession = await page
    .getByRole('heading', { level: 2, name: 'Time to make progress', exact: true })
    .boundingBox();
  const hostedHelp = await page
    .getByRole('heading', { level: 2, name: 'Optional help from LIA', exact: true })
    .boundingBox();
  expect(hostedSession).not.toBeNull();
  expect(hostedHelp).not.toBeNull();
  expect(Math.abs(hostedHelp!.x - hostedSession!.x)).toBeLessThan(1);
  expect(hostedHelp!.y).toBeGreaterThan(hostedSession!.y + 100);
});
