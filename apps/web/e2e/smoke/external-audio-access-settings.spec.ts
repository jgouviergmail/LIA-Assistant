/**
 * Settings › External access (Audio Direct) (spec 2026-12-15 § 5.1), hermetic: a key made behind
 * a re-authentication with its secret shown once and announced, a new secret by keyboard, a
 * revocation, the server's own address — at two widths, with no horizontal overflow.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect, waitForHydration, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { expectNoOverflow, prepareTheme } from './overflow-report';

// The /external-access/audio fixtures; importing the screen's types would pull JSX into the
// Node tsconfig.
interface Key {
  id: string;
  label: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
}
interface View {
  live_url: string;
  keys: Key[];
}

const translations: unknown = JSON.parse(
  readFileSync(path.join(__dirname, '../../locales/fr/translation.json'), 'utf8')
);
function copy(key: string): string {
  let value: unknown = translations;
  for (const part of key.split('.')) {
    if (!value || typeof value !== 'object') throw new Error(`Missing label: ${key}`);
    value = (value as Record<string, unknown>)[part];
  }
  if (typeof value !== 'string') throw new Error(`Missing label: ${key}`);
  return value;
}
const S = (key: string) => copy(`settings.external_audio_access.${key}`);

const ADDRESS = 'https://api.example.test/api/v1/assistant/live';
// Shorter than a real key: the secret scanner's rule leaves a fixture alone.
const SECRET = 'lak_fixture-e2e-audio-once';
const ROTATED = 'lak_fixture-e2e-audio-new';
const KEY_ID = '00000000-0000-4000-8000-000000000501';

function key(label: string, id: string): Key {
  return {
    id,
    label,
    prefix: 'lak_AbCdEfGh',
    created_at: '2026-12-16T08:00:00Z',
    last_used_at: null,
  };
}

const section = (page: Page) => page.locator('#settings-section-external-audio-access');

/** A row's action: its own button from `sm` up, behind the row's menu on a phone. */
async function rowAction(page: Page, label: string, action: string) {
  const row = section(page).getByRole('listitem').filter({ hasText: label });
  const direct = row.getByRole('button', { name: action });
  if (await direct.isVisible()) {
    await direct.click();
    return;
  }
  await row
    .getByRole('button', {
      name: copy('settings.external_audio_access.actions_named').replace('{{label}}', label),
    })
    .click();
  await page.getByRole('menuitem', { name: action }).click();
}

for (const [width, theme] of [
  [1280, 'light'],
  [360, 'dark'],
] as const) {
  test(`${width}px ${theme}: a key behind re-authentication, a new secret, a revocation`, async ({
    page,
    context,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 1000 });
    await prepareTheme(page, theme);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await authenticate({ language: 'fr', theme });
    let view: View = { live_url: ADDRESS, keys: [] };
    const posted: unknown[] = [];
    const rotated: string[] = [];
    const deleted: string[] = [];
    let verified = false;
    await mockApi([
      {
        url: '**/api/v1/config',
        method: 'GET',
        json: {
          ...appConfig,
          features: {
            ...appConfig.features,
            external_access_enabled: true,
            external_access_audio_direct_enabled: true,
          },
          capabilities: { external_access: { enabled: true, family: 'reach' } },
        },
      },
      { url: '**/api/v1/notifications/broadcasts/unread', method: 'GET', json: { broadcasts: [] } },
      { url: '**/api/v1/agents/runs/active', method: 'GET', json: { active: false } },
      {
        url: '**/api/v1/system-settings/debug-panel-status',
        method: 'GET',
        json: { enabled: false, user_access_available: false },
      },
      {
        url: '**/api/v1/habits/presence',
        method: 'POST',
        handler: route => route.fulfill({ status: 204, body: '' }),
      },
      idleNotificationStream,
      {
        url: '**/api/v1/external-access/audio',
        method: 'GET',
        handler: route => route.fulfill({ json: view }),
      },
      {
        url: '**/api/v1/external-access/audio/keys',
        method: 'POST',
        handler: route => {
          // A key is made only after a fresh re-authentication (the step-up guard).
          if (!verified) {
            return route.fulfill({ status: 403, json: { detail: { error: 'step_up_required' } } });
          }
          const body = route.request().postDataJSON() as { label: string };
          posted.push(body);
          const made = key(body.label, KEY_ID);
          view = { ...view, keys: [made, ...view.keys] };
          return route.fulfill({ status: 201, json: { key: made, secret: SECRET } });
        },
      },
      {
        url: /\/api\/v1\/external-access\/audio\/keys\/[^/]+\/rotate$/,
        method: 'POST',
        handler: route => {
          const id = route.request().url().split('/').at(-2) ?? '';
          rotated.push(id);
          const kept = view.keys.find(entry => entry.id === id);
          return route.fulfill({ json: { key: kept, secret: ROTATED } });
        },
      },
      {
        url: /\/api\/v1\/external-access\/audio\/keys\/[^/]+$/,
        method: 'DELETE',
        handler: route => {
          const id = route.request().url().split('/').pop() ?? '';
          deleted.push(id);
          view = { ...view, keys: view.keys.filter(entry => entry.id !== id) };
          return route.fulfill({ status: 204, body: '' });
        },
      },
      {
        url: '**/api/v1/auth/step-up/status',
        json: {
          methods: ['password'],
          password_set: true,
          step_up_valid_until: null,
          password_recovery: 'email_link',
          sign_in_provider: null,
        },
      },
      {
        url: '**/api/v1/auth/step-up/password',
        method: 'POST',
        handler: route => {
          verified = true;
          return route.fulfill({ json: { verified: true } });
        },
      },
    ]);

    await page.goto('/fr/dashboard/settings?section=external-audio-access');
    await waitForHydration(page, '#settings-section-external-audio-access');
    const panel = section(page);

    // The address a device opens its voice sessions at, as the server gives it, and what the
    // section says of whoever speaks to the device.
    await expect(panel.getByRole('textbox', { name: S('address_label') })).toHaveValue(ADDRESS);
    await expect(panel.getByText(S('consent_note'))).toBeVisible();
    await expect(panel.getByText(S('keys_empty'))).toBeVisible();
    await expectNoOverflow(page, `external audio access ${width} view`);

    // A key: a device name, the re-authentication first, then the secret, shown once and
    // announced.
    await panel.getByLabel(S('label_label')).fill('Compagnon du salon');
    await panel.getByRole('button', { name: S('create') }).click();
    const stepUp = page.getByRole('dialog');
    await expect(stepUp).toBeVisible();
    await stepUp.locator('input[type="password"]').fill('e2e-placeholder-password');
    await stepUp.getByRole('button', { name: /Vérifier/i }).click();
    // By its role: its copy control's name quotes the same label (« Copier · … »).
    await expect(panel.getByRole('textbox', { name: S('secret_label') })).toHaveValue(SECRET);
    await expect(page.getByRole('status').filter({ hasText: S('secret_label') })).toHaveCount(1);
    expect(posted).toEqual([{ label: 'Compagnon du salon' }]);
    const list = panel.getByRole('list', { name: S('keys_title') });
    await expect(list.getByRole('listitem')).toHaveCount(1);
    await expectNoOverflow(page, `external audio access ${width} key`);

    // A new secret on the same key (the re-authentication still holds).
    await rowAction(page, 'Compagnon du salon', S('rotate'));
    await expect.poll(() => rotated).toEqual([KEY_ID]);
    await expect(panel.getByRole('textbox', { name: S('secret_label') })).toHaveValue(ROTATED);

    // A revocation: the key goes, the list says there is none.
    await rowAction(page, 'Compagnon du salon', S('revoke'));
    await expect.poll(() => deleted).toEqual([KEY_ID]);
    await expect(panel.getByText(S('keys_empty'))).toBeVisible();
  });
}
