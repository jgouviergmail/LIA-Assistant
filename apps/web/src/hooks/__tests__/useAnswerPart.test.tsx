/**
 * A part of an answer read where a component draws it: pure while drawing, said after.
 *
 * A card that cannot read its piece of an answer draws nothing; the refusal is said
 * from an effect, once per refusal, never from the render that found it.
 */

import { renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { reportRefusedAnswer } = vi.hoisted(() => ({ reportRefusedAnswer: vi.fn() }));
vi.mock('@/lib/server-answer', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/server-answer')>()),
  reportRefusedAnswer,
}));

import { useAnswerItems, useAnswerPart } from '@/hooks/useAnswerPart';
import { z } from '@/lib/zod';

const piece = z.object({ id: z.string(), size: z.number() }).strict();
const origin = { method: 'GET', endpoint: '/conversations/me/messages', part: 'piece' } as const;

beforeEach(() => vi.clearAllMocks());

describe('useAnswerPart', () => {
  it('hands the part over as its schema shaped it, and says nothing', () => {
    const { result } = renderHook(() => useAnswerPart(piece, { id: 'a', size: 2 }, origin));

    expect(result.current).toEqual({ id: 'a', size: 2 });
    expect(reportRefusedAnswer).not.toHaveBeenCalled();
  });

  it('draws nothing from a part it cannot read, and says it once, after the render', () => {
    let reportedDuringRender = false;
    const { result, rerender } = renderHook(
      ({ value }: { value: unknown }) => {
        const read = useAnswerPart(piece, value, origin);
        reportedDuringRender ||= reportRefusedAnswer.mock.calls.length > 0 && read === null;
        return read;
      },
      { initialProps: { value: { id: 'a', size: 'two' } as unknown } }
    );

    expect(result.current).toBeNull();
    expect(reportedDuringRender).toBe(false);
    expect(reportRefusedAnswer).toHaveBeenCalledExactlyOnceWith(origin, 'invalid_type');

    // The same refusal drawn again is not said again; a part that reads is never said.
    rerender({ value: { id: 'a', size: 'two' } });
    rerender({ value: { id: 'a', size: 2 } });
    expect(reportRefusedAnswer).toHaveBeenCalledTimes(1);
  });

  it('says nothing for a part that is absent, which is not a refusal', () => {
    const { result } = renderHook(() => useAnswerPart(piece, undefined, origin));

    expect(result.current).toBeNull();
    expect(reportRefusedAnswer).not.toHaveBeenCalled();
  });
});

describe('useAnswerItems', () => {
  it('draws the items it reads and says the one it cannot, once, after the render', () => {
    const list = [
      { id: 'a', size: 1 },
      { id: 'b', size: 'two' },
      { id: 'c', size: 3 },
    ];
    let reportedDuringRender = false;
    const { result, rerender } = renderHook(
      ({ value }: { value: unknown }) => {
        const items = useAnswerItems(piece, value, origin);
        reportedDuringRender ||= reportRefusedAnswer.mock.calls.length > 0;
        return items;
      },
      { initialProps: { value: list as unknown } }
    );

    expect(result.current).toEqual([
      { id: 'a', size: 1 },
      { id: 'c', size: 3 },
    ]);
    expect(reportedDuringRender).toBe(false);
    expect(reportRefusedAnswer).toHaveBeenCalledExactlyOnceWith(origin, 'invalid_type');

    rerender({ value: list });
    expect(reportRefusedAnswer).toHaveBeenCalledTimes(1);
  });

  it('draws nothing for a value that is no list and says it; an absent list says nothing', () => {
    const { result, rerender } = renderHook(
      ({ value }: { value: unknown }) => useAnswerItems(piece, value, origin),
      { initialProps: { value: undefined as unknown } }
    );
    expect(result.current).toEqual([]);
    expect(reportRefusedAnswer).not.toHaveBeenCalled();

    rerender({ value: { id: 'a', size: 1 } });
    expect(result.current).toEqual([]);
    expect(reportRefusedAnswer).toHaveBeenCalledExactlyOnceWith(origin, 'invalid_type');
  });
});
