import { afterEach, expect, it, vi } from 'vitest';
import { waitForNativeHost } from '../native-host';

afterEach(() => vi.unstubAllGlobals());

it('waits for a hidden retained document to acquire a layout before starting its native worker', async () => {
  let notify = () => {};
  const disconnect = vi.fn();
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: () => void) {
        notify = callback;
      }
      observe() {}
      disconnect = disconnect;
    }
  );
  const host = document.createElement('div');
  let width = 0;
  Object.defineProperties(host, {
    clientWidth: { get: () => width },
    clientHeight: { get: () => 400 },
  });
  const started = vi.fn();
  const pending = waitForNativeHost(host, new AbortController().signal).then(started);
  await Promise.resolve();
  expect(started).not.toHaveBeenCalled();
  width = 600;
  notify();
  await pending;
  expect(started).toHaveBeenCalledOnce();
  expect(disconnect).toHaveBeenCalledOnce();
});

it('cancels a pending hidden mount and releases its observer without starting a worker', async () => {
  const disconnect = vi.fn();
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect = disconnect;
    }
  );
  const controller = new AbortController();
  const pending = waitForNativeHost(document.createElement('div'), controller.signal);
  const rejection = expect(pending).rejects.toHaveProperty('name', 'AbortError');
  controller.abort();
  await rejection;
  expect(disconnect).toHaveBeenCalledOnce();
});

it('starts a visible host immediately and refuses a mount already cancelled by navigation', async () => {
  const host = document.createElement('div');
  Object.defineProperties(host, { clientWidth: { value: 600 }, clientHeight: { value: 400 } });
  await expect(waitForNativeHost(host, new AbortController().signal)).resolves.toBeUndefined();
  const aborted = new AbortController();
  aborted.abort();
  await expect(waitForNativeHost(host, aborted.signal)).rejects.toHaveProperty(
    'name',
    'AbortError'
  );
});
