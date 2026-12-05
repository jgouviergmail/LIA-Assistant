import { act, renderHook } from '@testing-library/react';
import { expect, it } from 'vitest';
import type { WritingSelection } from '@/types/writing';
import { useWritingSelection } from '../useWritingSelection';

const passage = (start: number, end: number): WritingSelection => ({
  start,
  end,
  sectionStart: 0,
  sectionEnd: 40,
});

it('renders a passage told again never, a new passage or a refusal once', () => {
  let renders = 0;
  const { result } = renderHook(() => {
    renders++;
    return useWritingSelection();
  });

  act(() => result.current.select(passage(2, 5)));
  const shown = result.current.selection;
  const once = renders;
  // The editor reads its selection again: an equal passage in a new object.
  act(() => result.current.select(passage(2, 5)));
  act(() => result.current.select(passage(2, 5), false));
  expect(renders).toBe(once);
  expect(result.current.selection).toBe(shown);

  // The same passage, now refused: said, and the passage object kept.
  act(() => result.current.select(passage(2, 5), true));
  expect(renders).toBe(once + 1);
  expect(result.current.refused).toBe(true);
  expect(result.current.selection).toBe(shown);

  act(() => result.current.select(null));
  expect(result.current).toMatchObject({ selection: null, refused: false });
  expect(renders).toBe(once + 2);
});
