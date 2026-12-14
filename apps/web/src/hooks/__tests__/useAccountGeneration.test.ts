import { renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { useAccountGeneration } from '../useAccountGeneration';

function track(initial: string | null) {
  return renderHook(({ account }: { account: string | null }) => useAccountGeneration(account), {
    initialProps: { account: initial },
  });
}

describe('useAccountGeneration', () => {
  it('adopts the first account learnt: nothing was served before it', () => {
    const view = track(null);
    const before = view.result.current;
    view.rerender({ account: 'a' });
    expect(view.result.current).toBe(before);
  });

  it('moves on when an account is left, for another or for none', () => {
    const view = track('a');
    const first = view.result.current;
    view.rerender({ account: 'b' });
    const second = view.result.current;
    expect(second).toBeGreaterThan(first);
    view.rerender({ account: null });
    expect(view.result.current).toBeGreaterThan(second);
  });

  it('serves the next account from the generation that left the last one', () => {
    const view = track('a');
    view.rerender({ account: null });
    const signedOut = view.result.current;
    view.rerender({ account: 'b' });
    expect(view.result.current).toBe(signedOut);
  });

  it('holds still while the account does not change', () => {
    const view = track('a');
    const first = view.result.current;
    view.rerender({ account: 'a' });
    view.rerender({ account: 'a' });
    expect(view.result.current).toBe(first);
  });
});
