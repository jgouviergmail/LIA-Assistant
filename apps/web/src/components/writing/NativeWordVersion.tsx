'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import 'superdoc/style.css';
import '@superdoc/docx-engine/style.css';
import './native-word.css';
import { Button } from '@/components/ui/button';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { useWritingViewport } from '@/hooks/useWritingViewport';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { nameNativeSurfaces } from '@/lib/writing/native-open';
import {
  EMPTY_VERSION_STATE,
  mountNativeVersion,
  type NativeVersionSession,
} from '@/lib/writing/native-version';
import { ChangeWalk } from './ChangeWalk';

/**
 * The two pages, one over the other in a single cell: only the one shown takes the room. The
 * cell is as wide as the window gives it, never as wide as the paper: the engine fits the
 * page to that width (a cell sized by its content left the page cut on a phone).
 */
const STACK = 'grid min-w-0 grid-cols-1 [&>*]:col-start-1 [&>*]:row-start-1 [&>*]:min-w-0';

/**
 * A saved Word version in the history, on its own page: formatted as the editor shows the
 * document, read and never edited, with what it changed since the version before it marked
 * where it changed (additions in green, removals struck in red) and walked change by change.
 * The page opens on its first change. When the engine cannot mark the changes, the saved
 * version is shown as it is and `fallback` tells them; when it cannot open at all, `fallback`
 * stands in its place.
 */
export default function NativeWordVersion({
  lng,
  number,
  saved,
  before,
  fallback,
}: {
  lng: Language;
  /** The version's number: it names the page and signs the changes marked on it. */
  number: number;
  /** The saved version's package. */
  saved: string;
  /** The package of the version before it; null for the first version. */
  before: string | null;
  /** The same changes told in words, for when the page cannot show them. */
  fallback: ReactNode;
}) {
  const { t } = useTranslation(lng);
  const frame = useRef<HTMLDivElement>(null);
  const compared = useRef<HTMLDivElement>(null);
  const alone = useRef<HTMLDivElement>(null);
  const [session, setSession] = useState<NativeVersionSession | null>(null);
  const [engine, setEngine] = useState(EMPTY_VERSION_STATE);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [at, setAt] = useState(0);
  const opened = useRef(false);
  useWritingViewport(frame);
  // The labels, not `t`, key the engine: a new `t` must not open the version again.
  const label = t('writing.version', { number });
  const composition = t('writing.native.composition');

  useEffect(() => {
    const [marked, plain] = [compared.current, alone.current];
    if (!marked || !plain) return;
    const controller = new AbortController();
    let owned: NativeVersionSession | null = null;
    opened.current = false;
    const stopNaming = [marked, plain].map(host => nameNativeSurfaces(host, label, composition));
    void mountNativeVersion(
      { compared: marked, saved: plain },
      { saved, before },
      label,
      controller.signal,
      {
        state: setEngine,
        error: () => {
          if (!controller.signal.aborted) setFailed(true);
        },
      }
    )
      .then(port => {
        if (controller.signal.aborted) {
          port.dispose();
          return;
        }
        owned = port;
        port.fit();
        setSession(port);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => {
      controller.abort();
      stopNaming.forEach(stop => stop());
      setSession(null);
      setEngine(EMPTY_VERSION_STATE);
      owned?.dispose();
    };
  }, [saved, before, attempt, label, composition]);

  const walked = session?.compared === true && engine.listed && engine.total > 0;
  // The page opens on the first change once the engine has listed them.
  useEffect(() => {
    if (!session || !walked || opened.current) return;
    opened.current = true;
    void session.reveal(0);
  }, [session, walked]);

  const step = (by: 1 | -1) => {
    const next = (at + by + engine.total) % engine.total;
    setAt(next);
    void session?.reveal(next);
  };
  // The page shown, once the engine chose it: the other one takes no room.
  const shown = session ? (session.compared ? 'compared' : 'alone') : null;
  const unseen = session ? undefined : ({ visibility: 'hidden' } as const);

  // The same changes in words stand beside the page when the page cannot mark them.
  const told = shown === 'alone' && before !== null;
  return (
    // Focusable by script only: « Réessayer » goes away with the failure, the focus lands here.
    <div
      ref={frame}
      tabIndex={-1}
      className="min-w-0 space-y-3 outline-none"
      data-selection-assist="off"
    >
      {failed && (
        <div role="alert" className="rounded-lg border border-destructive/40 p-3 text-sm">
          {t('writing.native.unavailable')}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="ms-2"
            onClick={() => {
              frame.current?.focus();
              setFailed(false);
              setAt(0);
              setAttempt(value => value + 1);
            }}
          >
            {t('writing.retry')}
          </Button>
        </div>
      )}
      {(failed || told) && fallback}
      <section
        hidden={failed}
        aria-label={told ? label : t('writing.versionChanges')}
        className="min-w-0 space-y-2"
      >
        {!session && !failed && <LoadingAnnouncement />}
        {walked && (
          // The walk stays under the header while the window turns the pages.
          <ChangeWalk
            lng={lng}
            at={at}
            total={engine.total}
            onStep={step}
            className="sticky top-[var(--writing-header-bottom,0px)] z-10 rounded-lg border bg-card px-3 py-1"
          />
        )}
        {/* Read, never edited in place: the browser's own pinch zooms it on a phone. */}
        <div className="min-w-0 max-w-full overflow-x-auto rounded-lg bg-muted/40">
          <div className={STACK}>
            {[
              { key: 'compared', host: compared, used: before !== null },
              { key: 'alone', host: alone, used: true },
            ].map(page => (
              <div
                key={page.key}
                ref={page.host}
                hidden={!page.used || (shown !== null && shown !== page.key)}
                className="writing-native-host min-h-[55svh]"
                aria-busy={!session}
                // Laid out unseen until the engine has chosen the page it shows.
                style={unseen}
              />
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
