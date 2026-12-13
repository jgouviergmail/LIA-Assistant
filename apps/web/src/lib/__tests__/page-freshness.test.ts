/**
 * A page left open across a deployment runs another build than its server serves.
 *
 * It can tell by asking the server which build it serves, and the answer is held
 * to three rules: never claim a staleness that was not proven (an unstamped side,
 * an unreadable or absent answer is « unknown », and unknown is not stale), never
 * ask twice what one answer settles, and tell whoever listens exactly once.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

type PageFreshness = typeof import('../page-freshness');

/** The module as a page built with this stamp holds it: the stamp is read once, at load. */
async function pageBuiltAs(stamp: string | undefined): Promise<PageFreshness> {
  vi.stubEnv('NEXT_PUBLIC_BUILD_STAMP', stamp);
  vi.resetModules();
  return import('../page-freshness');
}

function serverAnswers(body: unknown, status = 200) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

beforeEach(() => vi.useFakeTimers());

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('a page asks whether it still runs the build its server serves', () => {
  it('asks nothing and claims nothing when it was built with no stamp', async () => {
    const fetchMock = serverAnswers({ build: 'b2' });
    const page = await pageBuiltAs(undefined);

    expect(await page.checkPageFreshness()).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('is fresh while the server serves its build, and asks once per trust window', async () => {
    const fetchMock = serverAnswers({ build: 'b1' });
    const page = await pageBuiltAs('b1');
    const told = vi.fn();
    page.onStalePage(told);

    expect(await page.checkPageFreshness()).toBe(false);
    expect(await page.checkPageFreshness()).toBe(false);
    expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
      '/api/build-stamp',
      expect.objectContaining({ credentials: 'omit' })
    );

    vi.advanceTimersByTime(page.VERDICT_TRUST_MS);
    expect(await page.checkPageFreshness()).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(told).not.toHaveBeenCalled();
  });

  it('asks again for a caller that refuses a verdict as old as the one it holds', async () => {
    const fetchMock = serverAnswers({ build: 'b1' });
    const page = await pageBuiltAs('b1');
    await page.checkPageFreshness();

    vi.advanceTimersByTime(5_000);
    // A deployment may have happened since: whoever must be sure says how old it accepts.
    expect(await page.checkPageFreshness(10_000)).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(await page.checkPageFreshness(5_000)).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('is stale for good once the server serves another build, and says it once', async () => {
    const fetchMock = serverAnswers({ build: 'b2' });
    const page = await pageBuiltAs('b1');
    const told = vi.fn();
    page.onStalePage(told);

    expect(await page.checkPageFreshness()).toBe(true);
    vi.advanceTimersByTime(page.VERDICT_TRUST_MS * 10);
    expect(await page.checkPageFreshness()).toBe(true);

    // A page cannot become fresh again without a reload: nothing is asked twice.
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(told).toHaveBeenCalledTimes(1);
  });

  it('tells a listener that arrives after the verdict, and none that left before it', async () => {
    serverAnswers({ build: 'b2' });
    const page = await pageBuiltAs('b1');
    const gone = vi.fn();
    page.onStalePage(gone)();

    await page.checkPageFreshness();
    const late = vi.fn();
    page.onStalePage(late);

    expect(late).toHaveBeenCalledTimes(1);
    expect(gone).not.toHaveBeenCalled();
  });

  it('keeps its verdict and tells the others when one listener fails', async () => {
    serverAnswers({ build: 'b2' });
    const page = await pageBuiltAs('b1');
    const told = vi.fn();
    page.onStalePage(() => {
      throw new Error('a listener of its own making');
    });
    page.onStalePage(told);

    await expect(page.checkPageFreshness()).resolves.toBe(true);
    expect(told).toHaveBeenCalledTimes(1);
  });

  it('says it again on request once stale, and says nothing while it is not', async () => {
    serverAnswers({ build: 'b1' });
    const fresh = await pageBuiltAs('b1');
    const untold = vi.fn();
    fresh.onStalePage(untold);
    await fresh.checkPageFreshness();
    fresh.remindStalePage();
    expect(untold).not.toHaveBeenCalled();

    serverAnswers({ build: 'b2' });
    const stale = await pageBuiltAs('b1');
    const told = vi.fn();
    stale.onStalePage(told);
    await stale.checkPageFreshness();
    // The person may have closed the notice: what next fails for that reason says it again.
    stale.remindStalePage();
    expect(told).toHaveBeenCalledTimes(2);
  });

  it.each([
    { said: 'an unstamped server', body: { build: null } },
    { said: 'no stamp at all', body: {} },
    { said: 'no object', body: null },
    { said: 'a stamp of another type', body: { build: 20261208 } },
    { said: 'an empty stamp', body: { build: '' } },
    { said: 'a stamp outside the bounded form', body: { build: 'b2 <script>' } },
  ])('never claims a staleness it cannot prove: $said', async ({ body }) => {
    serverAnswers(body);
    const page = await pageBuiltAs('b1');
    const told = vi.fn();
    page.onStalePage(told);

    expect(await page.checkPageFreshness()).toBe(false);
    expect(told).not.toHaveBeenCalled();
  });

  it.each([404, 500, 502])('never claims a staleness when the server answers %i', async status => {
    serverAnswers({ build: 'b2' }, status);
    const page = await pageBuiltAs('b1');

    expect(await page.checkPageFreshness()).toBe(false);
  });

  it('never claims a staleness when the server cannot be reached, and waits before asking again', async () => {
    const fetchMock = vi.fn(async (): Promise<Response> => {
      throw new TypeError('network down');
    });
    vi.stubGlobal('fetch', fetchMock);
    const page = await pageBuiltAs('b1');

    expect(await page.checkPageFreshness()).toBe(false);
    expect(await page.checkPageFreshness()).toBe(false);
    // A server that is down is not asked again at every refusal it causes.
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('asks once when two checks overlap, and both get the one verdict', async () => {
    let answer: (response: Response) => void = () => undefined;
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>(resolve => {
          answer = resolve;
        })
    );
    vi.stubGlobal('fetch', fetchMock);
    const page = await pageBuiltAs('b1');

    const first = page.checkPageFreshness();
    const second = page.checkPageFreshness();
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    answer(new Response(JSON.stringify({ build: 'b2' })));

    expect(await Promise.all([first, second])).toEqual([true, true]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
