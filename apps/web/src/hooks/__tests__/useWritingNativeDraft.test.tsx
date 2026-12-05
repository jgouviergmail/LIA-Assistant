import { act, renderHook } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { useWritingNativeDraft } from '../useWritingNativeDraft';

it('acknowledges only the exported generation when typing continues during export', async () => {
  const { result } = renderHook(() => useWritingNativeDraft(true));
  let release!: (blob: Blob) => void;
  act(() => {
    result.current.bind(
      () =>
        new Promise(resolve => {
          release = resolve;
        })
    );
  });
  act(() => result.current.changed());
  const pending = result.current.capture();
  act(() => result.current.changed());
  release(new Blob(['first generation']));
  const capture = await pending;
  act(() => result.current.acknowledge(capture));
  expect(result.current.dirty).toBe(true);
  expect(result.current.ready).toBe(true);
});

it('an old editor cannot acknowledge or unbind its replacement after restoration', async () => {
  const { result } = renderHook(() => useWritingNativeDraft(true));
  let detach!: () => void;
  act(() => {
    detach = result.current.bind(async () => new Blob(['old']));
    result.current.changed();
  });
  const old = await result.current.capture();
  act(() => result.current.reset());
  act(() => {
    result.current.bind(async () => new Blob(['restored']));
    result.current.changed();
  });
  act(() => {
    result.current.acknowledge(old);
    detach();
  });
  expect(result.current.dirty).toBe(true);
  expect(result.current.ready).toBe(true);
  const current = await result.current.capture();
  expect(await current.blob.text()).toBe('restored');
  act(() => result.current.acknowledge(current));
  expect(result.current.dirty).toBe(false);
});

it('waits for a pending native command before exporting and stamping the saved generation', async () => {
  const { result } = renderHook(() => useWritingNativeDraft(true));
  let finish!: () => void;
  const command = new Promise<void>(resolve => {
    finish = resolve;
  });
  const read = vi.fn(async () => new Blob(['formatted document']));
  act(() => {
    result.current.bind(read);
  });
  let operation!: Promise<void>;
  act(() => {
    operation = result.current.perform(() => command);
  });
  expect(result.current.pending).toBe(true);
  expect(result.current.dirty).toBe(true);
  const capturing = result.current.capture();
  expect(read).not.toHaveBeenCalled();
  await act(async () => {
    result.current.changed();
    finish();
    await operation;
  });
  const saved = await capturing;
  expect(saved.generation).toBe(1);
  expect(read).toHaveBeenCalledOnce();
  act(() => result.current.acknowledge(saved));
  expect(result.current.pending).toBe(false);
  expect(result.current.dirty).toBe(false);
});

it('an adoption cancels a waiting capture without exporting its replacement', async () => {
  const { result } = renderHook(() => useWritingNativeDraft(true));
  let finish!: () => void;
  const command = new Promise<void>(resolve => {
    finish = resolve;
  });
  act(() => result.current.bind(async () => new Blob(['old'])));
  let operation!: Promise<void>;
  await act(async () => {
    operation = result.current.perform(() => command);
  });
  const rejected = expect(result.current.capture()).rejects.toThrow('writing_native_stale');
  act(() => result.current.reset());
  const replacement = vi.fn(async () => new Blob(['replacement']));
  act(() => result.current.bind(replacement));
  await act(async () => {
    finish();
    await operation;
  });
  await rejected;
  expect(replacement).not.toHaveBeenCalled();
  expect(result.current.ready).toBe(true);
  expect(result.current.pending).toBe(false);
});

it('releases a failed operation and refuses a competing command without starting it', async () => {
  const { result } = renderHook(() => useWritingNativeDraft(true));
  let reject!: (error: Error) => void;
  const failing = new Promise<void>((_, fail) => {
    reject = fail;
  });
  let operation!: Promise<void>;
  await act(async () => {
    operation = result.current.perform(() => failing);
  });
  const competing = vi.fn(async () => {});
  await expect(result.current.perform(competing)).rejects.toThrow('writing_native_busy');
  expect(competing).not.toHaveBeenCalled();
  const refused = expect(operation).rejects.toThrow('command refused');
  await act(async () => {
    reject(new Error('command refused'));
    await refused;
  });
  expect(result.current.pending).toBe(false);
  await act(async () => {
    await result.current.perform(competing);
  });
  expect(competing).toHaveBeenCalledOnce();
});

it('retires callbacks belonging to an adopted editor and refuses capture after unbinding', async () => {
  const { result } = renderHook(() => useWritingNativeDraft(true));
  const old = result.current;
  act(() => result.current.reset());
  const read = vi.fn(async () => new Blob(['old']));
  act(() => {
    old.bind(read)();
    old.changed();
  });
  await expect(old.perform(async () => {})).rejects.toThrow('writing_native_busy');
  expect(result.current.dirty).toBe(false);
  expect(result.current.ready).toBe(false);
  let detach!: () => void;
  act(() => {
    detach = result.current.bind(read);
  });
  act(() => detach());
  expect(result.current.ready).toBe(false);
  await expect(result.current.capture()).rejects.toThrow('writing_native_not_ready');
  expect(read).not.toHaveBeenCalled();
});

it('renders once when typing begins, never per change after it, and tells every change', () => {
  let renders = 0;
  const { result } = renderHook(() => {
    renders++;
    return useWritingNativeDraft(true);
  });
  const heard = vi.fn();
  let stop!: () => void;
  act(() => {
    stop = result.current.onChange(heard);
  });
  const quiet = renders;

  act(() => result.current.changed());
  const typing = renders;
  act(() => {
    result.current.changed();
    result.current.changed();
  });

  // The first change makes the draft unsaved: one render. The next ones change nothing shown.
  expect(typing).toBe(quiet + 1);
  expect(renders).toBe(typing);
  expect(result.current.dirty).toBe(true);
  expect(heard).toHaveBeenCalledTimes(3);
  stop();
  act(() => result.current.changed());
  expect(heard).toHaveBeenCalledTimes(3);
});
