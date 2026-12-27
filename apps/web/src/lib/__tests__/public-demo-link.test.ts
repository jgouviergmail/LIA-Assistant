/**
 * The ONE door to the demonstrator's state (owner, 2026-12-20): the home page's calls to
 * action and the demo page read it, and a demonstrator that is switched off, silent or slow
 * reads as paused — never as a dead link, never as a spinner without end.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  PUBLIC_DEMO_LINK_ENDPOINT,
  isDemoOpen,
  readPublicDemoLink,
  type PublicDemoLink,
} from '../public-demo-link';

const CAPABILITIES = { memory: { enabled: true, family: 'remember' } };
const OPEN: PublicDemoLink = {
  enabled: true,
  url: 'https://demo.example',
  capabilities: CAPABILITIES,
};

describe('isDemoOpen', () => {
  it('is open only when switched on, addressed and answering', () => {
    expect(isDemoOpen(OPEN)).toBe(true);
    expect(isDemoOpen({ ...OPEN, enabled: false })).toBe(false);
    expect(isDemoOpen({ ...OPEN, url: null })).toBe(false);
    expect(isDemoOpen({ ...OPEN, url: '' })).toBe(false);
    // Switched on but silent: the relay could not read the demonstrator.
    expect(isDemoOpen({ ...OPEN, capabilities: null })).toBe(false);
    expect(isDemoOpen(null)).toBe(false);
  });
});

describe('readPublicDemoLink', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('asks the endpoint without any cookie and reads the answer', async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: () =>
        Promise.resolve({ enabled: true, url: 'https://demo.example', capabilities: CAPABILITIES }),
    });

    const link = await readPublicDemoLink(new AbortController().signal);

    expect(link).toEqual(OPEN);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain(PUBLIC_DEMO_LINK_ENDPOINT);
    expect(init).toMatchObject({ credentials: 'omit' });
  });

  it('reads a malformed capability block as « did not answer »', async () => {
    fetchMock.mockResolvedValue({
      ok: true,
      json: () =>
        Promise.resolve({ enabled: true, url: 'https://demo.example', capabilities: 'x' }),
    });

    expect(await readPublicDemoLink(new AbortController().signal)).toEqual({
      ...OPEN,
      capabilities: null,
    });
  });

  it.each([
    [
      'a refused answer',
      () => fetchMock.mockResolvedValue({ ok: false, json: () => Promise.resolve({}) }),
    ],
    ['a network failure', () => fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))],
    [
      'a body that is not JSON',
      () =>
        fetchMock.mockResolvedValue({ ok: true, json: () => Promise.reject(new SyntaxError('x')) }),
    ],
  ])('answers null on %s', async (_case, arrange) => {
    arrange();
    expect(await readPublicDemoLink(new AbortController().signal)).toBeNull();
  });

  it('gives up after its time limit instead of waiting forever', async () => {
    fetchMock.mockImplementation(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () =>
            reject(new DOMException('aborted', 'AbortError'))
          );
        })
    );

    expect(await readPublicDemoLink(new AbortController().signal, 10)).toBeNull();
  });

  it('stops when its caller leaves', async () => {
    const controller = new AbortController();
    fetchMock.mockImplementation(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () =>
            reject(new DOMException('aborted', 'AbortError'))
          );
        })
    );

    const pending = readPublicDemoLink(controller.signal);
    controller.abort();

    expect(await pending).toBeNull();
  });
});
