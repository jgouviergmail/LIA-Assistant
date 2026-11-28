import { afterEach, expect, it, vi } from 'vitest';
import { useFocusAudioStore } from '../focusAudioStore';

afterEach(() => useFocusAudioStore.setState({ owner: null }));

it('releases the audio claim when its owning player stops', () => {
  const player = Symbol('player');
  expect(useFocusAudioStore.getState().owner).toBeNull();
  useFocusAudioStore.getState().claim(player);
  expect(useFocusAudioStore.getState().owner).toBe(player);
  useFocusAudioStore.getState().release(player);
  expect(useFocusAudioStore.getState().owner).toBeNull();
});

it('keeps the new player in control when the previous player tears down late', () => {
  const previous = Symbol('previous');
  const current = Symbol('current');
  useFocusAudioStore.getState().claim(previous);
  useFocusAudioStore.getState().claim(current);
  const changed = vi.fn();
  const unsubscribe = useFocusAudioStore.subscribe(changed);
  try {
    useFocusAudioStore.getState().release(previous);
    expect(useFocusAudioStore.getState().owner).toBe(current);
    expect(changed).not.toHaveBeenCalled();
    useFocusAudioStore.getState().release(current);
    expect(useFocusAudioStore.getState().owner).toBeNull();
    expect(changed).toHaveBeenCalledOnce();
  } finally {
    unsubscribe();
  }
});
