import { describe, expect, it } from 'vitest';

import { OpeningTimings } from '../opening-timings';

function clock(start = 1_000) {
  let at = start;
  return {
    now: () => at,
    advance: (ms: number) => {
      at += ms;
    },
  };
}

describe('OpeningTimings', () => {
  it('reports each stage in whole milliseconds from the start click', () => {
    const c = clock();
    const timings = new OpeningTimings(c.now);
    c.advance(2_400.4);
    timings.mark('minted');
    c.advance(200);
    timings.mark('media');
    c.advance(2_500);
    timings.mark('connected');

    expect(timings.report()).toEqual({ minted_ms: 2_400, media_ms: 2_600, connected_ms: 5_100 });
  });

  it('keeps the FIRST time a stage is reached: a reconnection is not the opening', () => {
    const c = clock();
    const timings = new OpeningTimings(c.now);
    c.advance(1_000);
    timings.mark('connected');
    c.advance(30_000);
    timings.mark('connected');

    expect(timings.report()).toEqual({ connected_ms: 1_000 });
  });

  it('reports nothing when no stage was reached', () => {
    expect(new OpeningTimings(clock().now).report()).toBeNull();
  });

  it('never reports a negative delay when the clock moved backwards', () => {
    const c = clock();
    const timings = new OpeningTimings(c.now);
    c.advance(-50);
    timings.mark('minted');

    expect(timings.report()).toEqual({ minted_ms: 0 });
  });
});
