/**
 * The radio under the system's media controls (ADR-324): the keyboard's or the headset's keys
 * drive the station while it is on air — « next » skips to the next programme (owner request
 * 2026-12-03) — and every key is handed back once it is off. A key the browser refuses never
 * costs the others.
 */
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { IDLE_RADIO_VIEW, useRadioStore } from '@/stores/radioStore';

const player = vi.hoisted(() => ({
  resume: vi.fn(async () => undefined),
  pause: vi.fn(),
  stop: vi.fn(async () => undefined),
  skip: vi.fn(async () => undefined),
}));
vi.mock('@/lib/radio/player', () => ({ radioPlayer: () => player }));

import { useRadioMediaSession } from '../useRadioMediaSession';

type Handler = (() => void) | null;

/** The browser's media session: the handlers it holds, and the actions it refuses. */
class FakeMediaSession {
  readonly handlers = new Map<string, Handler>();
  readonly refused = new Set<string>();
  metadata: unknown = null;

  setActionHandler(action: string, handler: Handler): void {
    if (this.refused.has(action)) throw new TypeError(`${action} is not supported`);
    this.handlers.set(action, handler);
  }

  press(action: string): void {
    const handler = this.handlers.get(action);
    if (!handler) throw new Error(`no handler for ${action}`);
    handler();
  }
}

let session: FakeMediaSession;

beforeEach(() => {
  vi.clearAllMocks();
  session = new FakeMediaSession();
  Object.defineProperty(navigator, 'mediaSession', { configurable: true, value: session });
  useRadioStore.getState().setView(IDLE_RADIO_VIEW);
});

afterEach(() => {
  Reflect.deleteProperty(navigator, 'mediaSession');
  useRadioStore.getState().setView(IDLE_RADIO_VIEW);
});

function onAir(): void {
  act(() => useRadioStore.getState().setView({ ...IDLE_RADIO_VIEW, status: 'playing' }));
}

describe('useRadioMediaSession', () => {
  it('skips to the next programme on the « next » key while the station is on air', () => {
    renderHook(() => useRadioMediaSession('The nine o’clock news', 'Radio Alex'));
    expect(session.handlers.size).toBe(0); // off: the keys stay the browser's

    onAir();
    session.press('nexttrack');
    expect(player.skip).toHaveBeenCalledTimes(1);
    session.press('pause');
    expect(player.pause).toHaveBeenCalledTimes(1);
    session.press('play');
    expect(player.resume).toHaveBeenCalledTimes(1);
    session.press('stop');
    expect(player.stop).toHaveBeenCalledTimes(1);
  });

  it('hands every key back once the station is off', () => {
    renderHook(() => useRadioMediaSession(null, 'Radio Alex'));
    onAir();
    expect([...session.handlers.keys()].sort()).toEqual(['nexttrack', 'pause', 'play', 'stop']);

    act(() => useRadioStore.getState().setView(IDLE_RADIO_VIEW));
    expect([...session.handlers.values()].every(handler => handler === null)).toBe(true);
    expect(session.metadata).toBeNull();
  });

  it('keeps « next » and the other keys when the browser refuses one of them', () => {
    session.refused.add('stop');
    renderHook(() => useRadioMediaSession(null, 'Radio Alex'));
    onAir();
    expect(session.handlers.has('stop')).toBe(false);
    session.press('nexttrack');
    expect(player.skip).toHaveBeenCalledTimes(1);
  });
});
