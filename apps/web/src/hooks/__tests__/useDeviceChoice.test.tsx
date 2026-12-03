import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useDeviceChoice } from '@/hooks/useDeviceChoice';

const VALUES = ['all', 'platform'] as const;

afterEach(() => {
  window.localStorage.clear();
  vi.restoreAllMocks();
});

describe('a layout choice kept on the device', () => {
  it('opens on the fallback, keeps a choice and shares it between two readers', () => {
    const first = renderHook(() => useDeviceChoice('test_choice_a', VALUES, 'all'));
    const second = renderHook(() => useDeviceChoice('test_choice_a', VALUES, 'all'));
    expect(first.result.current[0]).toBe('all');
    act(() => first.result.current[1]('platform'));
    expect(first.result.current[0]).toBe('platform');
    expect(second.result.current[0]).toBe('platform');
    expect(window.localStorage.getItem('test_choice_a')).toBe('platform');
  });

  it('reads an unknown stored value as the fallback', () => {
    window.localStorage.setItem('test_choice_b', 'mosaic');
    const { result } = renderHook(() => useDeviceChoice('test_choice_b', VALUES, 'all'));
    expect(result.current[0]).toBe('all');
  });

  it('follows a change made in another tab', () => {
    const { result } = renderHook(() => useDeviceChoice('test_choice_c', VALUES, 'all'));
    act(() => {
      window.localStorage.setItem('test_choice_c', 'platform');
      window.dispatchEvent(new StorageEvent('storage', { key: 'test_choice_c' }));
    });
    expect(result.current[0]).toBe('platform');
  });

  it('keeps the choice for the page when the storage refuses it', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('refused');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('refused');
    });
    const { result } = renderHook(() => useDeviceChoice('test_choice_d', VALUES, 'all'));
    act(() => result.current[1]('platform'));
    expect(result.current[0]).toBe('platform');
  });
});
