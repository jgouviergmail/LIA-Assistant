/** A restored editor can first mount inside the retained, hidden document tab. */
export async function waitForNativeHost(host: HTMLElement, signal: AbortSignal): Promise<void> {
  signal.throwIfAborted();
  if (host.clientWidth && host.clientHeight) return;
  await new Promise<void>((resolve, reject) => {
    const cleanup = () => {
      observer.disconnect();
      signal.removeEventListener('abort', abort);
    };
    const abort = () => {
      cleanup();
      reject(signal.reason);
    };
    const observer = new ResizeObserver(() => {
      if (!host.clientWidth || !host.clientHeight) return;
      cleanup();
      resolve();
    });
    signal.addEventListener('abort', abort, { once: true });
    observer.observe(host);
  });
}
