/** Single-use email confirmation: actual hydration, server verdict and keyboard exit. */
import { test, expect } from '../fixtures';
import fr from '../../locales/fr/translation.json';

const token = 'verification+token/with=encoding';
const verificationUrl = `/fr/verify-email?token=${encodeURIComponent(token)}`;

test.beforeEach(async ({ mockApi }) => {
  // Unlike login/register, verification also probes the anonymous session.
  await mockApi([{ url: '**/api/v1/auth/me', method: 'GET', status: 401, json: {} }]);
});

for (const active of [true, false]) {
  test(`consumes the link once and shows the activation decision (${active})`, async ({
    page,
    mockApi,
    apiNetworkGuard,
  }) => {
    const submitted: string[] = [];
    const apiCalls: string[] = [];
    page.on('request', request => {
      const path = new URL(request.url()).pathname;
      if (path.startsWith('/api/v1/')) apiCalls.push(`${request.method()} ${path}`);
    });
    await mockApi([
      {
        url: '**/api/v1/auth/verify-email?*',
        method: 'POST',
        handler: async route => {
          submitted.push(new URL(route.request().url()).searchParams.get('token') ?? '');
          // Model the real production boundary: spending the token twice is refused.
          await route.fulfill(
            submitted.length === 1
              ? { status: 200, json: { is_active: active } }
              : { status: 401, json: { detail: 'token_already_used' } }
          );
        },
      },
      { url: '**/api/v1/auth/features', json: { mfa_enabled: false } },
    ]);

    await page.goto(verificationUrl);
    await expect(
      page.getByRole('heading', { name: fr.auth.verify_email.success_title })
    ).toBeVisible();
    await expect(
      page.getByText(
        active ? fr.auth.verify_email.success_hint_active : fr.auth.verify_email.success_hint
      )
    ).toBeVisible();
    expect(apiCalls.sort()).toEqual(['GET /api/v1/auth/me', 'POST /api/v1/auth/verify-email']);
    // Chromium probes the proxy itself with unrelated CONNECTs (see
    // api-isolation.spec). No app-origin request may escape interception.
    const appHost = new URL(page.url()).host;
    expect(apiNetworkGuard.blockedRequests.filter(request => request.includes(appHost))).toEqual(
      []
    );

    const back = page.getByRole('link', { name: fr.auth.verify_email.back_to_login });
    await back.focus();
    await expect(back).toBeFocused();
    await back.press('Enter');
    await expect(page.locator('input[type="email"]')).toBeVisible();
    expect(new URL(page.url()).pathname).toMatch(/\/login$/);
    expect(submitted).toEqual([token]);
  });
}

test('a refused link says it is invalid and offers accessible recovery links', async ({
  page,
  mockApi,
}) => {
  await mockApi([
    {
      url: '**/api/v1/auth/verify-email?*',
      method: 'POST',
      status: 401,
      json: { detail: 'token_already_used' },
    },
  ]);

  await page.goto(verificationUrl);
  await expect(page.getByRole('heading', { name: fr.auth.verify_email.error_title })).toBeVisible();
  await expect(page.getByText(fr.auth.verify_email.error_invalid_token)).toBeVisible();
  await expect(page.getByText('Unauthorized', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('link', { name: fr.auth.verify_email.back_to_login })).toBeVisible();
  await expect(page.getByRole('link', { name: fr.auth.verify_email.create_account })).toBeVisible();
});

test('a missing token is explained without a confirmation request', async ({ page }) => {
  const submitted: string[] = [];
  page.on('request', request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith('/api/v1/')) submitted.push(`${request.method()} ${path}`);
  });

  const sessionProbe = page.waitForResponse('**/api/v1/auth/me');
  await page.goto('/fr/verify-email');
  await sessionProbe;
  await expect(page.getByText(fr.auth.verify_email.error_missing_token)).toBeVisible();
  expect(submitted).toEqual(['GET /api/v1/auth/me']);
});
