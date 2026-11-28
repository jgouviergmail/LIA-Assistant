import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { installScreenObserver, type ScreenObserverHandle } from '@/__tests__/screen-observer';
import { apiClient } from '@/lib/api-client';
import { reportRouteMapLoad } from '@/lib/route-map-metering';
import { PAID_MAP_DWELL_MS, PAID_MAP_VISIBLE_SHARE, usePaidMap } from '../usePaidMap';

vi.mock('@/lib/route-map-metering', async original => ({
  ...(await original<typeof import('@/lib/route-map-metering')>()),
  reportRouteMapLoad: vi.fn(),
}));

const grant = { api_key: 'public-browser-key', load_token: 'account-bound-grant' };
const controller = { destroy: vi.fn() };
const mount = vi.fn(
  (
    _prepared: string,
    _element: HTMLDivElement,
    _grant: unknown,
    _failure: () => void,
    construct: () => void
  ) => {
    construct();
    return controller;
  }
);

function Card({ offered = true }: { offered?: boolean }) {
  const { state, coming, explicit, sentinel, element, activate } = usePaidMap({
    offered,
    prepare: async () => 'sdk',
    mount,
  });
  return (
    <div ref={sentinel}>
      <div ref={element} />
      <output aria-label="state">{state}</output>
      <output aria-label="coming">{String(coming)}</output>
      {explicit && (
        <button type="button" onClick={() => void activate()}>
          Ask for the map
        </button>
      )}
    </div>
  );
}

/** Let the admission, the SDK and the mount settle: three awaited steps and their renders. */
async function settle() {
  await act(async () => {
    for (let turn = 0; turn < 6; turn++) await Promise.resolve();
  });
}
async function wait(ms: number) {
  await act(async () => {
    vi.advanceTimersByTime(ms);
    await Promise.resolve();
  });
}
const shownState = () => screen.getByRole('status', { name: 'state' }).textContent;
const isComing = () => screen.getByRole('status', { name: 'coming' }).textContent;
const ask = () => screen.queryByRole('button', { name: 'Ask for the map' });

let onScreen: ScreenObserverHandle;
beforeEach(() => {
  // The test owns the clock: « left before the wait ended » is told from « never armed ».
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  onScreen = installScreenObserver();
  vi.mocked(reportRouteMapLoad).mockResolvedValue();
  vi.spyOn(apiClient, 'post').mockResolvedValue(grant);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe('a paid map comes by itself once its card is looked at', () => {
  it('asks for the map only when the card has STAYED on screen, and once', async () => {
    render(<Card />);
    expect(isComing()).toBe('true');
    expect(ask()).toBeNull();
    expect(apiClient.post).not.toHaveBeenCalled();

    await onScreen.reveal(PAID_MAP_DWELL_MS - 1);
    expect(apiClient.post).not.toHaveBeenCalled();
    await wait(1);
    expect(apiClient.post).toHaveBeenCalledExactlyOnceWith(
      '/connectors/google-maps/load-admissions',
      undefined,
      expect.objectContaining({ signal: expect.any(AbortSignal) })
    );
    await settle();

    expect(shownState()).toBe('ready');
    expect(isComing()).toBe('false');
    expect(ask()).toBeNull();
    expect(mount).toHaveBeenCalledOnce();
    expect(reportRouteMapLoad).toHaveBeenCalledExactlyOnceWith('account-bound-grant');
    // A map that is there watches the screen no more: scrolling it back in costs nothing.
    expect(onScreen.watched()).toBe(0);
    await onScreen.reveal(PAID_MAP_DWELL_MS * 2);
    expect(apiClient.post).toHaveBeenCalledOnce();
  });

  it('never asks for a card that left before the wait ended, and waits afresh when it returns', async () => {
    render(<Card />);
    await onScreen.reveal(PAID_MAP_DWELL_MS - 1);
    await onScreen.conceal();
    await wait(PAID_MAP_DWELL_MS * 3);
    expect(apiClient.post).not.toHaveBeenCalled();
    expect(shownState()).toBe('idle');

    await onScreen.reveal(PAID_MAP_DWELL_MS - 1);
    expect(apiClient.post).not.toHaveBeenCalled();
    await wait(1);
    expect(apiClient.post).toHaveBeenCalledOnce();
  });

  it('waits for a real share of the card, never a sliver at the edge', () => {
    render(<Card />);
    expect(PAID_MAP_VISIBLE_SHARE).toBeGreaterThan(0);
    expect(onScreen.thresholds()).toEqual([PAID_MAP_VISIBLE_SHARE]);
  });

  it('watches nothing and offers nothing where no map is offered', async () => {
    render(<Card offered={false} />);
    expect(onScreen.watched()).toBe(0);
    expect(isComing()).toBe('false');
    expect(ask()).toBeNull();
    await onScreen.reveal(PAID_MAP_DWELL_MS * 2);
    expect(apiClient.post).not.toHaveBeenCalled();
  });

  it('starts watching when the offer arrives after the card', async () => {
    const view = render(<Card offered={false} />);
    view.rerender(<Card />);
    expect(onScreen.watched()).toBe(1);
    await onScreen.reveal(PAID_MAP_DWELL_MS);
    expect(apiClient.post).toHaveBeenCalledOnce();
  });

  it('asks for nothing after the card is gone', async () => {
    const view = render(<Card />);
    await onScreen.reveal(PAID_MAP_DWELL_MS - 1);
    view.unmount();
    vi.advanceTimersByTime(PAID_MAP_DWELL_MS * 3);
    expect(apiClient.post).not.toHaveBeenCalled();
  });
});

describe('a map that did not come by itself is asked of the person', () => {
  it('says nothing of a refused automatic load, asks instead, and never tries again by itself', async () => {
    vi.mocked(apiClient.post).mockRejectedValueOnce(new Error('429'));
    render(<Card />);
    await onScreen.reveal(PAID_MAP_DWELL_MS);
    await settle();

    expect(shownState()).toBe('idle');
    expect(isComing()).toBe('false');
    expect(ask()).toBeVisible();
    expect(mount).not.toHaveBeenCalled();
    expect(reportRouteMapLoad).not.toHaveBeenCalled();
    expect(onScreen.watched()).toBe(0);
    await onScreen.reveal(PAID_MAP_DWELL_MS * 2);
    expect(apiClient.post).toHaveBeenCalledOnce();
  });

  it('keeps the control the person acts from through the load they started and after it', async () => {
    vi.mocked(apiClient.post).mockRejectedValueOnce(new Error('429'));
    render(<Card />);
    await onScreen.reveal(PAID_MAP_DWELL_MS);
    await settle();
    const control = ask();
    control?.focus();

    fireEvent.click(control!);
    expect(shownState()).toBe('loading');
    expect(ask()).toBe(control);
    await settle();

    expect(shownState()).toBe('ready');
    expect(ask()).toBe(control);
    expect(control).toHaveFocus();
    expect(apiClient.post).toHaveBeenCalledTimes(2);
    expect(mount).toHaveBeenCalledOnce();
  });

  it('tells a failure of the load the person asked for', async () => {
    vi.mocked(apiClient.post).mockRejectedValue(new Error('offline'));
    render(<Card />);
    await onScreen.reveal(PAID_MAP_DWELL_MS);
    await settle();
    expect(shownState()).toBe('idle');

    fireEvent.click(ask()!);
    await settle();
    expect(shownState()).toBe('error');
    expect(ask()).toBeVisible();
  });

  it('asks the person when a map that came by itself fails afterwards', async () => {
    render(<Card />);
    await onScreen.reveal(PAID_MAP_DWELL_MS);
    await settle();
    expect(shownState()).toBe('ready');

    act(() => mount.mock.calls[0][3]());
    expect(shownState()).toBe('error');
    expect(controller.destroy).toHaveBeenCalledOnce();
    expect(ask()).toBeVisible();
    // Nothing reloads by itself: the next map is the person's to ask for.
    expect(onScreen.watched()).toBe(0);
    expect(apiClient.post).toHaveBeenCalledOnce();
  });

  it('asks at once on an engine that cannot watch the screen', async () => {
    vi.stubGlobal('IntersectionObserver', undefined);
    render(<Card />);
    expect(isComing()).toBe('false');
    expect(ask()).toBeVisible();
    await wait(PAID_MAP_DWELL_MS * 2);
    expect(apiClient.post).not.toHaveBeenCalled();
  });
});
