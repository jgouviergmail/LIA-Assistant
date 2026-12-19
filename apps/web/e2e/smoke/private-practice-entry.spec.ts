/** Both hosts must present the creation form or the current private practice on first entry and return. */
import { test, expect } from '../fixtures';
import { focusWorkspace, activeFocusInterval } from '../fixtures/focus-session';
import { theatreWorkspace, theatreAttempt } from '../fixtures/training';
import { allowAuthoredSeats, installInertWorldAdmission } from '../fixtures/world-session';
import { revealWorldControls } from '../fixtures/world-admission';
import { minimizeCompanion } from '../fixtures/companion';
import { appConfig } from '../fixtures/dashboard-shell';
import { WORLD } from '../../src/features/world/definition';
import { compilePoseSlots } from '../../src/features/world/pose-slots';
import fr from '../../locales/fr/translation.json';
import { suiteNow } from '../fixtures/clock';

for (const feature of ['focus', 'theatre'] as const) {
  for (const host of ['dashboard', 'world'] as const) {
    for (const state of ['empty', 'running', 'paused'] as const) {
      const active = state !== 'empty';
      test(
        feature +
          ' opens ' +
          {
            empty: 'its creation form',
            running: 'its current practice',
            paused: 'its paused practice',
          }[state] +
          ' in ' +
          host,
        async ({ page, authenticate, mockApi, apiNetworkGuard, baseURL, browserName }) => {
          const user = await authenticate({ language: 'fr' });
          await minimizeCompanion(page);
          if (!baseURL) throw new Error('A local HTTP server is required');
          const stream = apiNetworkGuard.openIdleNotifications(baseURL);
          const focus = focusWorkspace();
          const rehearsal = theatreAttempt({ phase: state === 'paused' ? 'paused' : 'practising' });
          let current = active;
          if (active) {
            focus.current = activeFocusInterval(suiteNow());
            if (state === 'paused') {
              focus.current.phase = 'paused';
              focus.current.paused_at = focus.server_now;
            }
          }
          if (host === 'world') {
            const key = feature === 'focus' ? 'home-lounge' : 'theatre-sign';
            const prop = WORLD.props.find(item => item.key === key);
            if (!prop) throw new Error('Missing private practice entrance');
            const seat = compilePoseSlots(WORLD).find(slot => slot.prop === prop.id);
            if (feature === 'focus' && !seat) throw new Error('Missing authored lounge seat');
            await installInertWorldAdmission(page, user.id, {
              spawn: seat?.approach ?? {
                x: prop.x + prop.width / 2,
                y: Math.ceil(prop.y + prop.depth) + 0.5,
              },
              commands: seat ? allowAuthoredSeats().authority : undefined,
            });
          }
          const writes: string[] = [];
          page.on('request', request => {
            if (request.method() !== 'GET' && /\/api\/v1\/(focus|training)\b/.test(request.url()))
              writes.push(request.url());
          });
          await mockApi([
            { url: stream.url, method: 'GET', handler: route => route.continue() },
            {
              url: '**/api/v1/config',
              json: {
                ...appConfig,
                features: {
                  ...appConfig.features,
                  world_enabled: true,
                  theatre_enabled: true,
                },
              },
            },
            { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: focus }) },
            { url: '**/api/v1/focus/shared', json: { server_now: focus.server_now, rhythms: [] } },
            {
              url: /\/api\/v1\/training\/theatre(?:\?.*)?$/,
              handler: route =>
                route.fulfill({ json: theatreWorkspace(current ? rehearsal : undefined) }),
            },
            {
              url: '**/api/v1/training/attempts/' + rehearsal.id,
              handler: route =>
                route.fulfill(current ? { json: rehearsal } : { status: 404, json: {} }),
            },
            { url: '**/api/v1/training/attempts/' + rehearsal.id + '/saved-outcome', json: null },
          ]);
          await page.goto('/fr/dashboard/' + (host === 'world' ? 'world' : feature));
          if (host === 'world') {
            await page.locator('.world-admission input[type="checkbox"]').check();
            await page.locator('.world-admission button[type="submit"]').click();
            await expect(page.locator('[data-world-status="shared"]')).toBeVisible();
            // On a wide screen the place's action lives in the world's commands menu.
            await revealWorldControls(page);
            const control = page.getByRole('button', {
              name: new RegExp(fr.world.activities[feature] + '$'),
            });
            await expect(control).toBeVisible();
            await control.focus();
            await page.keyboard.press('Enter');
          }
          const surface =
            host === 'world' ? page.locator('[data-world-native-panel]') : page.getByRole('main');
          const tab = surface.getByRole('tab', {
            name: feature === 'focus' ? fr.focus.session : fr.theatre.practice,
            exact: true,
          });
          const content =
            state === 'paused'
              ? surface.getByRole('button', {
                  name: feature === 'focus' ? fr.focus.resume_timer : fr.theatre.resume,
                  exact: true,
                })
              : active
                ? feature === 'focus'
                  ? surface.getByRole('timer')
                  : surface.getByRole('button', { name: fr.theatre.pause, exact: true })
                : surface.getByLabel(
                    feature === 'focus' ? fr.focus.intention : fr.theatre.exercise_title,
                    { exact: true }
                  );
          await expect(tab).toHaveAttribute('aria-selected', 'true');
          await expect(content).toBeVisible();
          if (browserName === 'webkit' && host === 'world' && state === 'empty')
            await surface.screenshot({ path: test.info().outputPath(feature + '-creation.png') });
          await surface
            .getByRole('tab', {
              name: feature === 'focus' ? fr.focus.history_tab : fr.theatre.history,
              exact: true,
            })
            .click();
          await tab.click();
          await expect(content).toBeVisible();
          if (active) {
            // Another client removes the current practice while this tab is open.
            current = false;
            focus.current = null;
            await page.evaluate(() => window.dispatchEvent(new Event('online')));
            await expect(
              surface.getByLabel(
                feature === 'focus' ? fr.focus.intention : fr.theatre.exercise_title,
                { exact: true }
              )
            ).toBeVisible();
          }
          expect(writes).toEqual([]);
        }
      );
    }
  }
}

test('a finite rehearsal deadline reopens a blank form before the next poll', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  await authenticate({ language: 'fr' });
  await minimizeCompanion(page);
  if (!baseURL) throw new Error('A local HTTP server is required');
  const stream = apiNetworkGuard.openIdleNotifications(baseURL);
  const started = new Date(suiteNow());
  const rehearsal = theatreAttempt({
    expires_at: new Date(started.getTime() + 60_000).toISOString(),
  });
  const workspace = theatreWorkspace(rehearsal);
  workspace.server_now = started.toISOString();
  workspace.bounds.poll_seconds = 120;
  await page.clock.install({ time: started });
  await mockApi([
    { url: stream.url, method: 'GET', handler: route => route.continue() },
    { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: workspace },
    { url: '**/api/v1/training/attempts/' + rehearsal.id, json: rehearsal },
    { url: '**/api/v1/training/attempts/' + rehearsal.id + '/saved-outcome', json: null },
  ]);
  await page.goto('/fr/dashboard/theatre');
  await expect(page.getByRole('button', { name: fr.theatre.pause, exact: true })).toBeVisible();
  await page.clock.fastForward(61_000);
  await expect(page.getByLabel(fr.theatre.exercise_title, { exact: true })).toHaveValue('');
  await expect(page.getByText(rehearsal.preparation.title, { exact: true })).toHaveCount(0);
});

test('a temporary read failure keeps the rehearsal until erasure is confirmed', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  await authenticate({ language: 'fr' });
  await minimizeCompanion(page);
  if (!baseURL) throw new Error('A local HTTP server is required');
  const stream = apiNetworkGuard.openIdleNotifications(baseURL);
  const rehearsal = theatreAttempt({ expires_at: null });
  let status = 200;
  const detailPath = '/api/v1/training/attempts/' + rehearsal.id;
  await mockApi([
    { url: stream.url, method: 'GET', handler: route => route.continue() },
    { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: theatreWorkspace(rehearsal) },
    {
      url: '**' + detailPath,
      handler: route => route.fulfill({ status, json: status === 200 ? rehearsal : {} }),
    },
    { url: '**' + detailPath + '/saved-outcome', json: null },
  ]);
  await page.goto('/fr/dashboard/theatre');
  const pause = page.getByRole('button', { name: fr.theatre.pause, exact: true });
  await expect(pause).toBeVisible();
  async function refreshAs(code: number) {
    status = code;
    const received = page.waitForResponse(
      r => new URL(r.url()).pathname === detailPath && r.status() === code
    );
    await page.evaluate(() => window.dispatchEvent(new Event('online')));
    await received;
  }
  await refreshAs(503);
  await expect(pause).toBeVisible();
  await expect(page.getByLabel(fr.theatre.exercise_title, { exact: true })).toHaveCount(0);
  await refreshAs(410);
  await expect(page.getByLabel(fr.theatre.exercise_title, { exact: true })).toHaveValue('');
});
