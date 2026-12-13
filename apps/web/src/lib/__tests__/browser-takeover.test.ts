import { describe, expect, it } from 'vitest';
import {
  FIT_STEP,
  fitChanged,
  frameFit,
  liveViewUrl,
  parseLiveMessage,
  TAKEOVER_METADATA_KEY,
  takeoverCardSchema,
  takeoverExpired,
  tapPosition,
} from '@/lib/browser-takeover';
import { peekItems } from '@/lib/server-answer';

/** The cards an answer carries, as `BrowserTakeoverCards` reads them through the door. */
function takeoverCardsOf(metadata: Record<string, unknown> | undefined) {
  return peekItems(takeoverCardSchema, metadata?.[TAKEOVER_METADATA_KEY]).items;
}

const card = {
  takeover_id: 't-1',
  site: 'example.org',
  reason: 'sign_in',
  expires_at: '2999-01-01T00:00:00+00:00',
};

describe('takeover cards in an answer (ADR-403)', () => {
  it('keeps only the well-formed cards', () => {
    expect(
      takeoverCardsOf({
        browser_takeovers: [card, { ...card, reason: 'solve_it_for_me' }, { site: 'x' }, 'junk'],
      })
    ).toEqual([card]);
  });

  it('reads nothing from an answer without cards', () => {
    expect(takeoverCardsOf(undefined)).toEqual([]);
    expect(takeoverCardsOf({ browser_takeovers: 'not a list' })).toEqual([]);
  });

  it('says a page past its deadline, or with an unreadable one, no longer waits', () => {
    const now = Date.parse('2026-12-07T10:00:00Z');
    expect(takeoverExpired({ expires_at: '2026-12-07T10:05:00Z' }, now)).toBe(false);
    expect(takeoverExpired({ expires_at: '2026-12-07T09:59:59Z' }, now)).toBe(true);
    expect(takeoverExpired({ expires_at: 'never' }, now)).toBe(true);
  });
});

describe('the live view socket', () => {
  it('opens on the API origin, never a relative path when one is configured', () => {
    const location = { protocol: 'https:', host: 'app.example' };
    expect(liveViewUrl('a b', 'https://api.example/', location)).toBe(
      'wss://api.example/api/v1/browser/takeovers/live?ticket=a%20b'
    );
    expect(liveViewUrl('tk', undefined, location)).toBe(
      'wss://app.example/api/v1/browser/takeovers/live?ticket=tk'
    );
    expect(liveViewUrl('tk', '', { protocol: 'http:', host: 'lan.local:3000' })).toBe(
      'ws://lan.local:3000/api/v1/browser/takeovers/live?ticket=tk'
    );
  });

  it('reads the messages it knows and nothing else', () => {
    expect(parseLiveMessage('{"type":"frame","data":"abc","width":1280,"height":720}')).toEqual({
      type: 'frame',
      data: 'abc',
      width: 1280,
      height: 720,
    });
    expect(parseLiveMessage('{"type":"dialog","message":"Sure?"}')).toEqual({
      type: 'dialog',
      message: 'Sure?',
    });
    expect(parseLiveMessage('{"type":"ended","outcome":"done"}')).toEqual({
      type: 'ended',
      outcome: 'done',
    });
    expect(parseLiveMessage('{"type":"ended","outcome":"exploded"}')).toBeNull();
    expect(parseLiveMessage('{"type":"frame","data":1}')).toBeNull();
    expect(parseLiveMessage('not json')).toBeNull();
    expect(parseLiveMessage(new ArrayBuffer(2))).toBeNull();
  });
});

describe('a tap on the shown frame', () => {
  const box = { left: 10, top: 20, width: 200, height: 100 };

  it('becomes a position within the frame', () => {
    expect(tapPosition(110, 70, box)).toEqual({ x: 0.5, y: 0.5 });
    expect(tapPosition(10, 20, box)).toEqual({ x: 0, y: 0 });
  });

  it('outside it, or on a frame with no size, is no tap', () => {
    expect(tapPosition(5, 70, box)).toBeNull();
    expect(tapPosition(110, 70, { ...box, width: 0 })).toBeNull();
  });
});

describe('the page laid out for the box it is shown in', () => {
  it('takes the box inside its border, in whole pixels', () => {
    expect(frameFit({ width: 366.6, height: 602.4 })).toEqual({ width: 364, height: 600 });
  });

  it('asks for nothing while the box has no size', () => {
    expect(frameFit({ width: 0, height: 600 })).toBeNull();
    expect(frameFit({ width: 2, height: 2 })).toBeNull();
  });

  it('lays the page out again only when the box really moved', () => {
    const fit = { width: 364, height: 600 };
    expect(fitChanged(null, fit)).toBe(true);
    expect(fitChanged(fit, { width: 364 + FIT_STEP - 1, height: 600 })).toBe(false);
    expect(fitChanged(fit, { width: 364, height: 600 + FIT_STEP })).toBe(true);
  });
});
