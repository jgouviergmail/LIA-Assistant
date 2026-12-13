/**
 * Settings › External access (spec 2026-11-29 §11, ADR-420), hermetic: the person's switch by
 * keyboard, a key made behind a re-authentication with its secret shown once, a Complete key
 * through its second step, a revocation, and the integration guide with the instance's own
 * address — at two widths, with no horizontal overflow.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect, waitForHydration, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { expectNoOverflow, prepareTheme } from './overflow-report';

// The /external-access fixtures; importing the screen's types would pull JSX into the Node tsconfig.
interface Key {
  id: string;
  label: string;
  prefix: string;
  level: string;
  concise_answers: boolean;
  created_at: string;
  last_used_at: string | null;
}
interface View {
  enabled: boolean;
  rest_url: string;
  keys: Key[];
  full_dispenses: string[];
  wait_default_seconds: number;
  wait_max_seconds: number;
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
const S = (key: string) => copy(`settings.external_access.${key}`);

const ADDRESS = 'https://api.example.test/api/v1/assistant';
// Shorter than a real key: the secret scanner's rule leaves a fixture alone.
const SECRET = 'lak_fixture-e2e-shown-once';
const KEY_ID = '00000000-0000-4000-8000-000000000401';

function key(label: string, level: string, id = KEY_ID): Key {
  return {
    id,
    label,
    prefix: 'lak_AbCdEfGh',
    level,
    concise_answers: false,
    created_at: '2026-12-11T08:00:00Z',
    last_used_at: null,
  };
}

const section = (page: Page) => page.locator('#settings-section-external-access');

for (const [width, theme] of [
  [1280, 'light'],
  [360, 'dark'],
] as const) {
  test(`${width}px ${theme}: a key behind re-authentication, a Complete key, a revocation, the guide`, async ({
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
    let view: View = {
      enabled: false,
      rest_url: ADDRESS,
      keys: [],
      full_dispenses: ['mail', 'sms'],
      wait_default_seconds: 25,
      wait_max_seconds: 90,
    };
    const patched: unknown[] = [];
    const posted: unknown[] = [];
    const deleted: string[] = [];
    let verified = false;
    await mockApi([
      {
        url: '**/api/v1/config',
        method: 'GET',
        json: {
          ...appConfig,
          features: { ...appConfig.features, external_access_enabled: true },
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
        url: '**/api/v1/external-access',
        method: 'GET',
        handler: route => route.fulfill({ json: view }),
      },
      {
        url: '**/api/v1/external-access/preferences',
        method: 'PATCH',
        handler: route => {
          const body = route.request().postDataJSON() as { enabled: boolean };
          patched.push(body);
          view = { ...view, enabled: body.enabled };
          return route.fulfill({ json: { enabled: body.enabled } });
        },
      },
      {
        url: '**/api/v1/external-access/keys',
        method: 'POST',
        handler: route => {
          // A key is made only after a fresh re-authentication (the step-up guard).
          if (!verified) {
            return route.fulfill({ status: 403, json: { detail: { error: 'step_up_required' } } });
          }
          const body = route.request().postDataJSON() as { label: string; level: string };
          posted.push(body);
          const made = key(body.label, body.level, `${KEY_ID.slice(0, -1)}${posted.length + 1}`);
          view = { ...view, keys: [made, ...view.keys] };
          return route.fulfill({ status: 201, json: { key: made, secret: SECRET } });
        },
      },
      {
        url: /\/api\/v1\/external-access\/keys\/[^/]+$/,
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

    await page.goto('/fr/dashboard/settings?section=external-access');
    await waitForHydration(page, '#settings-section-external-access');
    const panel = section(page);

    // The person's switch, by keyboard.
    const toggle = panel.getByRole('switch', { name: S('switch_label') });
    await toggle.focus();
    await page.keyboard.press('Space');
    await expect.poll(() => patched).toEqual([{ enabled: true }]);

    // The one address a device calls, as the server gives it, with its copy control.
    await expect(panel.getByRole('textbox', { name: S('address_label') })).toHaveValue(ADDRESS);
    await expectNoOverflow(page, `external access ${width} view`);

    // A Standard key: the re-authentication first, then the secret, shown once and announced.
    await panel.getByLabel(S('label_label')).fill('iPhone');
    await panel.getByRole('button', { name: S('create') }).click();
    const stepUp = page.getByRole('dialog');
    await expect(stepUp).toBeVisible();
    await stepUp.locator('input[type="password"]').fill('e2e-placeholder-password');
    await stepUp.getByRole('button', { name: /Vérifier/i }).click();
    // By its role: its copy control's name quotes the same label (« Copier · … »).
    await expect(panel.getByRole('textbox', { name: S('secret_label') })).toHaveValue(SECRET);
    await expect(page.getByRole('status').filter({ hasText: S('secret_label') })).toHaveCount(1);
    expect(posted).toEqual([{ label: 'iPhone', level: 'standard', concise_answers: false }]);

    // A Complete key: its second step lists what the server says LIA will no longer ask.
    await panel.getByLabel(S('label_label')).fill('Raccourci');
    await panel.getByRole('button', { name: S('levels.full.label') }).click();
    await panel.getByRole('button', { name: S('create') }).click();
    const step = page.getByRole('alertdialog', { name: S('full_step.title') });
    await expect(step).toBeVisible();
    await expect(step.getByRole('listitem')).toHaveText([
      copy('settings.act_authorizations.acts.mail'),
      copy('settings.act_authorizations.acts.sms'),
    ]);
    expect(posted).toHaveLength(1);
    await step.getByRole('button', { name: S('full_step.confirm') }).click();
    await expect.poll(() => posted).toHaveLength(2);
    expect(posted[1]).toEqual({ label: 'Raccourci', level: 'full', concise_answers: false });
    await expectNoOverflow(page, `external access ${width} keys`);

    // A revocation: its row's action, on a phone behind the row's menu.
    const list = panel.getByRole('list', { name: S('keys_title') });
    await expect(list.getByRole('listitem')).toHaveCount(2);
    const iphone = list.getByRole('listitem').filter({ hasText: 'iPhone' });
    const revoke = iphone.getByRole('button', { name: S('revoke') });
    if (await revoke.isVisible()) {
      await revoke.click();
    } else {
      await iphone
        .getByRole('button', {
          name: copy('settings.external_access.actions_named').replace('{{label}}', 'iPhone'),
        })
        .click();
      await page.getByRole('menuitem', { name: S('revoke') }).click();
    }
    await expect.poll(() => deleted.length).toBe(1);
    await expect(list.getByRole('listitem')).toHaveCount(1);

    // The guide, with the instance's own address written in.
    await panel.getByRole('link', { name: S('guide_link') }).click();
    await expect(page.getByRole('heading', { level: 1, name: S('title') })).toBeVisible();
    await expect(page.getByText(ADDRESS, { exact: true }).first()).toBeVisible();
    await expect(page.getByText('{{REST_URL}}')).toHaveCount(0);
    await expectNoOverflow(page, `external access ${width} guide`);
  });
}
