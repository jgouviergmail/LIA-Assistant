import type { Config, SuperDoc } from 'superdoc';
import { waitForNativeHost } from './native-host';
import { packageBytes } from './version-outline';

/**
 * How a native instance opens: the editor of the person's document, or a proposal shown and
 * reviewed apart from it. Everything else (assets, workers, fonts, telemetry) is the same.
 */
export type NativeOpenOptions = Pick<Config, 'documentMode' | 'viewing' | 'user' | 'trackChanges'>;

/** Open one SuperDoc instance in `host` and resolve once the document is ready. */
export async function openNativeWord(
  host: HTMLElement,
  file: File,
  signal: AbortSignal,
  error: () => void,
  options: NativeOpenOptions = {}
): Promise<SuperDoc> {
  await waitForNativeHost(host, signal);
  const { SuperDoc } = await import('superdoc');
  signal.throwIfAborted();
  let ready!: () => void, failed!: () => void;
  const opened = new Promise<void>((resolve, reject) => {
    ready = resolve;
    failed = () => reject(new Error('writing_native_unavailable'));
  });
  const instance = new SuperDoc({
    selector: host,
    document: file,
    ui: false,
    allowSelectionInViewMode: true,
    telemetry: { enabled: false },
    fonts: { resolveAssetUrl: ({ file }) => `/word/fonts/${file}` },
    workerUrls: { document: '/word/document-worker.mjs' },
    ...options,
    onReady: ready,
    onContentError: () => {
      failed();
      error();
    },
    onException: () => {
      failed();
      error();
    },
  });
  signal.addEventListener('abort', failed, { once: true });
  try {
    await opened;
    signal.throwIfAborted();
    return instance;
  } catch (cause) {
    instance.destroy();
    throw cause;
  } finally {
    signal.removeEventListener('abort', failed);
  }
}

/** A retained native package, as a file the engine opens. */
export function nativeFile(base64: string): File {
  return new File([packageBytes(base64)], 'document.docx', {
    type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  });
}

/** The engine's surfaces that take a name: the page and the composer, never its semantic copy. */
const NAMED_SURFACES =
  ':is([role="textbox"],[role="document"]):not([data-v2-print-semantics]),textarea';

/**
 * Keep an engine's surfaces named in the person's language and its ARIA valid, as the engine
 * redraws them: the page (`textbox` while editing, `document` while viewing) takes `label`,
 * the input composer `composition`. In viewing mode the engine writes `aria-readonly` on its
 * `document`, which ARIA does not allow there (a document is never edited): it is removed.
 * The engine's semantic copy of the page (a `document` it writes inside the page, in every
 * mode, for assistive reading and printing) stays unnamed: named like the page, a read-only
 * page was announced as two documents of the same name (measured 2026-12-04).
 *
 * @returns Stop watching the host.
 */
export function nameNativeSurfaces(
  host: HTMLElement,
  label: string,
  composition: string
): () => void {
  const apply = () => {
    host.querySelectorAll(NAMED_SURFACES).forEach(field => {
      const name = field.tagName === 'TEXTAREA' ? composition : label;
      if (field.getAttribute('aria-label') !== name) field.setAttribute('aria-label', name);
      if (field.getAttribute('role') === 'document' && field.hasAttribute('aria-readonly'))
        field.removeAttribute('aria-readonly');
    });
  };
  const observer = new MutationObserver(apply);
  observer.observe(host, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['role', 'aria-readonly', 'aria-label'],
  });
  apply();
  return () => observer.disconnect();
}
