'use client';

/**
 * What can be seen of a document, read through the API (ADR-369, lot 14).
 *
 * A read that starts costs a transfer the server does not take back when the page drops it, so
 * it starts once the page has settled: Strict Mode's first effect and a document only passed over
 * read nothing. Loading is derived from the document's identity, so another document never shows
 * the previous one as its answer; a read under way is dropped when another takes its place.
 * `none` says there is nothing to show of the document, the caller says it or stays silent;
 * `failed` says the read did not end, and `retry` reads again.
 *
 * A re-read of the SAME document — a retry, a new `revision` of it — keeps what is shown, the
 * failure included, until its own answer lands (`refreshing`; owner rule 2026-11-26), and an
 * image's blob leaves only once another answer has replaced it.
 */
import { useCallback, useEffect, useState } from 'react';

import type { QueryParamValue } from '@/lib/api-client';
import { getApiErrorFields } from '@/lib/api-error';
import { workbenchRefusal, type WorkbenchRefusal } from '@/lib/workbench/errors';
import { paramsOf, serialiseParams } from '@/lib/workbench/params';
import { shownOf, type Shown } from '@/lib/workbench/shown';

export type ShownState =
  | { kind: 'loading' }
  | { kind: 'none' }
  | { kind: 'failed'; refusal: WorkbenchRefusal | null }
  | Shown;

export interface ShownRead {
  state: ShownState;
  /** A re-read of this document is on its way; `state` still shows the last answer. */
  refreshing: boolean;
  /** Reads the document again. */
  retry: () => void;
}

const LOADING: ShownState = { kind: 'loading' };
/** How long a document stays chosen before it is read. */
const SETTLE_MS = 150;
/** What the API answers of a document nothing can show. */
const NOTHING_TO_SHOW = 'not_supported_by_provider';

function failureOf(error: unknown): ShownState {
  return getApiErrorFields(error)?.code === NOTHING_TO_SHOW
    ? { kind: 'none' }
    : { kind: 'failed', refusal: workbenchRefusal(error) };
}

/**
 * @param path - Where it is read; null reads nothing.
 * @param params - What names it; part of its identity.
 * @param revision - A version of the same document (its modification stamp): a new one re-reads
 *   it in place.
 * @returns What is known of it so far, and how to read it again.
 */
export function useShownDocument(
  path: string | null,
  params: Readonly<Record<string, QueryParamValue>>,
  revision: string | number | null = null
): ShownRead {
  const serialised = serialiseParams(params);
  const [attempt, setAttempt] = useState(0);
  const identity = `${path}:${serialised}`;
  const key = `${identity}:${revision ?? ''}:${attempt}`;
  const [read, setRead] = useState<{ identity: string; key: string; state: ShownState } | null>(
    null
  );

  useEffect(() => {
    if (path === null) return;
    const stop = new AbortController();
    const askedIdentity = `${path}:${serialised}`;
    const asked = `${askedIdentity}:${revision ?? ''}:${attempt}`;
    const start = window.setTimeout(() => {
      shownOf(path, paramsOf(serialised), stop.signal).then(
        state => {
          // A blob read for a page that left is let go at once; a shown one is the screen's.
          if (stop.signal.aborted) {
            if (state.kind === 'image') URL.revokeObjectURL(state.url);
            return;
          }
          setRead({ identity: askedIdentity, key: asked, state });
        },
        (error: unknown) => {
          if (!stop.signal.aborted)
            setRead({ identity: askedIdentity, key: asked, state: failureOf(error) });
        }
      );
    }, SETTLE_MS);
    return () => {
      window.clearTimeout(start);
      stop.abort();
    };
  }, [path, serialised, attempt, revision]);

  // The blob of the image on screen leaves when another answer replaces it, or with the page.
  const shownUrl = read?.state.kind === 'image' ? read.state.url : null;
  useEffect(
    () => () => {
      if (shownUrl) URL.revokeObjectURL(shownUrl);
    },
    [shownUrl]
  );

  const retry = useCallback(() => setAttempt(count => count + 1), []);
  const answered = read?.identity === identity;
  return {
    state: answered ? read.state : LOADING,
    refreshing: answered && read.key !== key,
    retry,
  };
}
