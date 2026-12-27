/**
 * « Voir LIA en action » on the home page: a way into the demo page while the demonstrator is
 * open, a greyed « Démo en pause » otherwise (owner, 2026-12-20) — switched off, silent and
 * unreachable all read as paused, and nothing ever points at a dead demonstrator.
 */

import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { DemoCallToAction } from '../DemoCallToAction';

const fetchMock = vi.fn();
const CAPABILITIES = { memory: { enabled: true, family: 'remember' } };

function answer(body: unknown): void {
  fetchMock.mockResolvedValue({ ok: true, json: () => Promise.resolve(body) });
}

function renderCta() {
  return render(
    <DemoCallToAction href="/demo" label="Voir LIA en action" pausedLabel="Démo en pause" />
  );
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe('DemoCallToAction', () => {
  it('leads to the demo page while the demonstrator is open', async () => {
    answer({ enabled: true, url: 'https://demo.example', capabilities: CAPABILITIES });
    renderCta();

    const link = await screen.findByRole('link', { name: 'Voir LIA en action' });
    expect(link).toHaveAttribute('href', '/demo');
  });

  it.each([
    ['switched off', { enabled: false, url: null }],
    ['switched on but silent', { enabled: true, url: 'https://demo.example', capabilities: null }],
  ])('says « Démo en pause » when the demonstrator is %s', async (_case, body) => {
    answer(body);
    renderCta();

    const paused = await screen.findByRole('button', { name: 'Démo en pause' });
    expect(paused).toHaveAttribute('aria-disabled', 'true');
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('says « Démo en pause » when the state cannot be read at all', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));
    renderCta();

    expect(await screen.findByRole('button', { name: 'Démo en pause' })).toBeInTheDocument();
  });

  it('abandons its read when it leaves the page', async () => {
    let seen: AbortSignal | undefined;
    fetchMock.mockImplementation((_url: string, init: RequestInit) => {
      seen = init.signal ?? undefined;
      return new Promise(() => undefined);
    });
    const { unmount } = renderCta();
    await waitFor(() => expect(seen).toBeDefined());

    unmount();

    expect(seen?.aborted).toBe(true);
  });
});
