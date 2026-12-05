'use client';

import { useEffect, useRef, useState } from 'react';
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
  openNativeVersion,
  type NativeVersionSession,
  type VersionSessionState,
} from '@/lib/writing/native-version';
import { ChangeWalk } from './ChangeWalk';

/**
 * The two pages, one over the other in a single cell: only the one shown takes the room. The
 * cell is as wide as the window gives it, never as wide as the paper: the engine fits the
 * page to that width (a cell sized by its content left the page cut on a phone).
 */
const STACK = 'grid min-w-0 grid-cols-1 [&>*]:col-start-1 [&>*]:row-start-1 [&>*]:min-w-0';

/** The bar that stays under the header while the window turns the pages. */
const BAR =
  'sticky top-[var(--writing-header-bottom,0px)] z-10 rounded-lg border bg-card px-3 py-1';

/** What the person does that takes the page over: the version no longer moves on its own. */
const TAKEOVER = ['wheel', 'touchmove', 'keydown', 'pointerdown'] as const;

/** What the page cannot mark, said in words beside it: removed paragraphs, pages, styles. */
function VersionNotes({ lng, engine }: { lng: Language; engine: VersionSessionState }) {
  const { t } = useTranslation(lng);
  const notes = [
    engine.phase === 'unchanged' && t('writing.versionPage.unchanged'),
    engine.phase === 'unmarked' && t('writing.versionPage.unmarked'),
    engine.phase === 'outlined' &&
      engine.removed > 0 &&
      t('writing.versionPage.removed', { count: engine.removed }),
    engine.layout && t('writing.versionPage.layout'),
    engine.styles && t('writing.versionPage.styles'),
  ].filter(note => typeof note === 'string');
  if (notes.length === 0) return null;
  return (
    <div className="space-y-1 text-sm text-muted-foreground">
      {notes.map(note => (
        <p key={note}>{note}</p>
      ))}
    </div>
  );
}

/**
 * A saved Word version in the history, on its own page: formatted as the editor shows the
 * document, read and never edited, with what it changed since the version before it marked
 * where it changed (owner request 2026-12-04: the page alone, never its words told apart).
 * The page shows as soon as it is open; the changes are marked as soon as they are known: as
 * revisions where the engine can write them (additions in green, removals struck in red,
 * formatting in orange), else as the paragraphs the version changed or added, outlined. They
 * are walked change by change.
 */
export default function NativeWordVersion({
  lng,
  number,
  saved,
  before,
}: {
  lng: Language;
  /** The version's number: it names the page and signs the changes marked on it. */
  number: number;
  /** The saved version's package. */
  saved: string;
  /**
   * The package of the version before it: null for the first version, undefined when there is
   * a version before it whose package cannot be read (the page is then shown as it is).
   */
  before: string | null | undefined;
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
  const moved = useRef(false);
  // The walk stands on a change once one was brought into view.
  const placed = useRef(false);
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
    placed.current = false;
    const stopNaming = [marked, plain].map(host => nameNativeSurfaces(host, label, composition));
    void openNativeVersion(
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
      setAt(0);
      owned?.dispose();
    };
  }, [saved, before, attempt, label, composition]);

  // Once the page is shown, whatever the person does with it is theirs: the page no longer
  // jumps to a change when the marks arrive.
  useEffect(() => {
    if (!session) return;
    moved.current = false;
    const take = () => {
      moved.current = true;
    };
    for (const kind of TAKEOVER)
      window.addEventListener(kind, take, { capture: true, passive: true });
    return () => {
      for (const kind of TAKEOVER) window.removeEventListener(kind, take, { capture: true });
    };
  }, [session]);

  const walked =
    session !== null &&
    (engine.phase === 'tracked' || engine.phase === 'outlined') &&
    engine.total > 0;
  // The page opens on its first change once the changes are marked, unless the person has
  // taken the page over meanwhile.
  useEffect(() => {
    if (!session || !walked || opened.current) return;
    opened.current = true;
    if (moved.current) return;
    placed.current = true;
    void session.reveal(0);
  }, [session, walked]);

  const step = (by: 1 | -1) => {
    // Not brought into view yet (the person had taken the page over): « next » goes to the
    // first change, which the walk already says it stands on.
    const next = !placed.current && by === 1 ? at : (at + by + engine.total) % engine.total;
    placed.current = true;
    setAt(next);
    void session?.reveal(next);
  };
  // The page shown: the saved version's own, until the revisions replace it.
  const shown = session ? (engine.phase === 'tracked' ? 'compared' : 'saved') : null;
  const pages = [
    { key: 'compared', host: compared, used: typeof before === 'string' },
    { key: 'saved', host: alone, used: true },
  ] as const;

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
      <section
        hidden={failed}
        aria-label={t('writing.versionChanges')}
        className="min-w-0 space-y-2"
      >
        {!session && !failed && <LoadingAnnouncement />}
        {session && engine.phase === 'marking' && (
          <p role="status" className={`${BAR} py-2 text-xs text-muted-foreground`}>
            {t(
              engine.provisional
                ? 'writing.versionPage.markingOutlined'
                : 'writing.versionPage.marking'
            )}
          </p>
        )}
        {walked && (
          <ChangeWalk
            lng={lng}
            at={at}
            total={engine.total}
            onStep={step}
            legend={t(
              engine.phase === 'outlined'
                ? 'writing.versionPage.outlineLegend'
                : 'writing.versionPage.revisionsLegend'
            )}
            className={BAR}
          />
        )}
        {session && <VersionNotes lng={lng} engine={engine} />}
        {/* Read, never edited in place: the browser's own pinch zooms it on a phone. */}
        <div className="min-w-0 max-w-full overflow-x-auto rounded-lg bg-muted/40">
          <div className={`writing-review-palette ${STACK}`}>
            {pages.map(page => (
              <div
                key={page.key}
                ref={page.host}
                // A page laid out unseen (opening, or carrying the revisions being written)
                // keeps its room; one let go takes none.
                hidden={
                  !page.used ||
                  (shown !== null &&
                    shown !== page.key &&
                    !(page.key === 'compared' && engine.phase === 'marking'))
                }
                className="writing-native-host min-h-[55svh]"
                aria-busy={shown !== page.key}
                style={shown === page.key ? undefined : { visibility: 'hidden' }}
              />
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
