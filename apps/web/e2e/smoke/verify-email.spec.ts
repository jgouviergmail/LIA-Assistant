/**
 * The e-mail verification page spends the link's single-use token ONCE, signed in or not
 * (demonstrator report, 2026-12-14). Signed in, the page sent it twice, about a hundred
 * milliseconds apart: the account key around the whole application remounted the page when
 * `/auth/me` answered, the server verified the address on the first request and refused the
 * second as a reused token, and the page showed that refusal on a verified account
 * (production: `email_verified`, then `email_verification_token_reused` 92 ms later, the same
 * pair at every opening).
 */
import type { Route } from '@playwright/test';

import { test, expect } from '../fixtures';

/** How long nothing more may be sent once the account is known. */
const QUIET_MS = 1_000;

for (const signedIn of [false, true]) {
  test(`the verification link is spent once and reads as verified, ${
    signedIn ? 'signed in' : 'signed out'
  }`, async ({ page, authenticate, mockApi }) => {
    if (signedIn) {
      await authenticate({ language: 'en' });
    } else {
      await mockApi([{ url: '**/api/v1/auth/me', status: 401, json: { detail: 'anonymous' } }]);
    }
    const sent: string[] = [];
    let accountRead = !signedIn;
    page.on('response', response => {
      if (response.url().includes('/api/v1/auth/me')) accountRead = true;
    });
    await mockApi([
      {
        url: /\/api\/v1\/auth\/verify-email\?/,
        method: 'POST',
        // The server's single-use rule: the first request verifies, any later one is refused.
        handler: async (route: Route) => {
          sent.push(route.request().url());
          await route.fulfill(
            sent.length === 1
              ? { status: 200, json: { id: 'u-1', is_active: true, is_verified: true } }
              : { status: 401, json: { detail: 'Email verification token already used' } }
          );
        },
      },
    ]);

    await page.goto('/en/verify-email?token=e2e-single-use');
    const heading = page.getByRole('heading', { level: 1 });
    await expect(heading).toHaveText('Email verified successfully!');
    // The account is known before the count is read, then a quiet second: an absence is proven
    // over a bounded window, and a remount the account caused re-sends within milliseconds.
    await expect.poll(() => accountRead).toBe(true);
    await page.waitForTimeout(QUIET_MS);
    await expect(heading).toHaveText('Email verified successfully!');
    expect(sent).toHaveLength(1);
  });
}
