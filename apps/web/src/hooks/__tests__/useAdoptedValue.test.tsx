/**
 * useAdoptedValue — a field follows the server's value unless the person is changing it, so a
 * re-read never takes away what is being typed (owner rule 2026-11-26).
 */
import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { useAdoptedValue } from '../useAdoptedValue';

function field(initial: number) {
  return renderHook(({ server }: { server: number }) => useAdoptedValue(server), {
    initialProps: { server: initial },
  });
}

describe('useAdoptedValue', () => {
  it('adopts a value the server read late or changed while the field is untouched', () => {
    const { result, rerender } = field(0);
    rerender({ server: 5000 });
    expect(result.current[0]).toBe(5000);
    rerender({ server: 6000 });
    expect(result.current[0]).toBe(6000);
  });

  it('keeps what the person is typing when the server answers something else', () => {
    const { result, rerender } = field(5000);
    act(() => result.current[1](7000));
    rerender({ server: 6000 });
    expect(result.current[0]).toBe(7000);
  });

  it('follows the server again once the field holds what the server says', () => {
    const { result, rerender } = field(5000);
    act(() => result.current[1](7000));
    // The save landed: the server now says what was typed.
    rerender({ server: 7000 });
    expect(result.current[0]).toBe(7000);
    rerender({ server: 8000 });
    expect(result.current[0]).toBe(8000);
  });
});
