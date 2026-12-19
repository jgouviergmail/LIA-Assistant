/**
 * A session the server ended leaves none of its account's kept entries in the browser (ADR-422
 * amendment 2026-12-19): the feed the page last showed lives as long as a session that can show
 * it. A step-up 401 is a typo, not an ended session: what is kept stays.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import apiClient, { ApiError, redirectToLogin } from '../api-client';
import { keepFeed, readKeptFeed } from '../feed/kept';
import type { FeedResponse } from '../feed/schemas';

const NOW = Date.parse('2026-12-19T09:00:00Z');
const FEED: FeedResponse = {
  cards: [],
  totals: [],
  built_at: '2026-12-19T08:30:00Z',
  next_refresh_at: null,
  seen_at: null,
  refresh_minutes: 60,
  depth_days: 7,
  cut: false,
  grounds: {},
};

function response401(url: string): Response {
  const res = new Response(JSON.stringify({ detail: 'Not authenticated' }), {
    status: 401,
    headers: { 'content-type': 'application/json' },
  });
  Object.defineProperty(res, 'url', { value: url });
  return res;
}

describe('an ended session and what the browser kept for it', () => {
  const originalLocation = window.location;

  function openPage(pathname: string): void {
    Object.defineProperty(window, 'location', {
      writable: true,
      value: { ...originalLocation, pathname, href: '' },
    });
  }

  beforeEach(() => {
    localStorage.clear();
    keepFeed('user-a', FEED, NOW);
  });

  afterEach(() => {
    Object.defineProperty(window, 'location', { writable: true, value: originalLocation });
    vi.restoreAllMocks();
  });

  it('a 401 on a page of the application removes the kept feed before leaving for the login', async () => {
    openPage('/fr/dashboard/feed');
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      response401('https://api.example.dev/api/v1/feed')
    );

    await expect(apiClient.get('/feed')).rejects.toBeInstanceOf(ApiError);

    expect(readKeptFeed('user-a', NOW)).toBeNull();
    expect(window.location.href).toBe('/fr/login');
  });

  it('a 401 on a public page removes it too: no session, nothing kept for one', async () => {
    openPage('/fr/faq');
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      response401('https://api.example.dev/api/v1/auth/me')
    );

    await expect(apiClient.get('/auth/me')).rejects.toBeInstanceOf(ApiError);

    expect(readKeptFeed('user-a', NOW)).toBeNull();
    expect(window.location.href).toBe('');
  });

  it('a revoked session said by a stream leaves nothing kept either', () => {
    openPage('/fr/dashboard');

    redirectToLogin();

    expect(readKeptFeed('user-a', NOW)).toBeNull();
  });

  it('a step-up 401 is a typo, not an ended session: what is kept stays', async () => {
    openPage('/fr/dashboard/settings');
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      response401('https://api.example.dev/api/v1/auth/step-up/password')
    );

    await expect(apiClient.post('/auth/step-up/password', { password: 'typo' })).rejects.toEqual(
      expect.objectContaining({ status: 401 })
    );

    expect(readKeptFeed('user-a', NOW)).toEqual(FEED);
  });
});
