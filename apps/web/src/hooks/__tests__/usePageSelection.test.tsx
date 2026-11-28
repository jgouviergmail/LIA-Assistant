import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { usePageSelection } from '@/hooks/usePageSelection';

describe('usePageSelection', () => {
  it('selects, toggles back and states the page as none, some or all', () => {
    const { result } = renderHook(() => usePageSelection(['a', 'b', 'c']));
    expect(result.current.pageState).toBe('none');
    act(() => result.current.toggle('b'));
    expect(result.current.chosen).toEqual(['b']);
    expect(result.current.pageState).toBe('some');
    act(() => result.current.selectAll());
    expect(result.current.chosen).toEqual(['a', 'b', 'c']);
    expect(result.current.pageState).toBe('all');
    act(() => result.current.toggle('a'));
    expect(result.current.isSelected('a')).toBe(false);
    act(() => result.current.clear());
    expect(result.current.chosen).toEqual([]);
  });

  it('forgets a row that left the page without an effect', () => {
    const { result, rerender } = renderHook(({ ids }) => usePageSelection(ids), {
      initialProps: { ids: ['a', 'b'] },
    });
    act(() => result.current.selectAll());
    rerender({ ids: ['b', 'c'] });
    expect(result.current.chosen).toEqual(['b']);
    expect(result.current.pageState).toBe('some');
  });
});
