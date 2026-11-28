import { describe, expect, it } from 'vitest';

import { exchangeSettled, trainingRunBusy, type RunView } from '../training-run';

function view(overrides: Partial<RunView> = {}): RunView {
  return {
    sequenceBusy: false,
    canWrite: true,
    run: { status: 'idle' },
    workspace: { data: { unfinished_run: null, unfinished_live: null } },
    ...overrides,
  };
}

describe('a paid run under way', () => {
  it('is none when nothing runs', () => {
    expect(trainingRunBusy(view())).toBe(false);
  });

  it.each([
    ['a sequence is being written', view({ sequenceBusy: true })],
    ['a request is out', view({ run: { status: 'busy' } })],
    [
      'the server still holds one from another tab',
      view({ workspace: { data: { unfinished_run: { id: 'r' }, unfinished_live: null } } }),
    ],
  ])('is one while %s', (_, state) => {
    expect(trainingRunBusy(state)).toBe(true);
  });

  it('is none before the workspace was read', () => {
    expect(trainingRunBusy(view({ workspace: { data: undefined } }))).toBe(false);
  });
});

describe('a stopped exchange that may be acted on', () => {
  it.each(['paused', 'review', 'closed'])('is settled once %s', phase => {
    expect(exchangeSettled(view(), { phase })).toBe(true);
  });

  it.each(['preparing', 'ready', 'practising'])('is not while %s', phase => {
    expect(exchangeSettled(view(), { phase })).toBe(false);
  });

  it('waits for a run under way, a voice connection still closing, and a writable session', () => {
    expect(exchangeSettled(view({ run: { status: 'busy' } }), { phase: 'review' })).toBe(false);
    expect(
      exchangeSettled(
        view({ workspace: { data: { unfinished_run: null, unfinished_live: { id: 'l' } } } }),
        { phase: 'review' }
      )
    ).toBe(false);
    expect(exchangeSettled(view({ canWrite: false }), { phase: 'review' })).toBe(false);
  });
});
