'use client';

import { useEffect, useEffectEvent, useRef, useState } from 'react';
import 'superdoc/style.css';
import '@superdoc/docx-engine/style.css';
import './native-word.css';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { RetryButton } from '@/components/ui/retry-button';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { WRITING_API, WRITING_PRIVATE } from '@/hooks/useWriting';
import { useWritingFigure } from '@/hooks/useWritingFigure';
import { useNativeWordTouchSelection } from '@/hooks/useNativeWordTouchSelection';
import { useNativeWordZoom } from '@/hooks/useNativeWordZoom';
import type { NativeWritingDraft } from '@/hooks/useWritingNativeDraft';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { capabilityAvailable } from '@/lib/capability-availability';
import { formatFileSize } from '@/lib/format';
import { documentMayTakeFocus, type WritingLanding } from '@/lib/writing/first-change';
import {
  EMPTY_NATIVE_STATE,
  mountNativeWord,
  type NativeImagePlace,
  type NativeWordSession,
} from '@/lib/writing/native-editor';
import { nativeFile, nameNativeSurfaces } from '@/lib/writing/native-open';
import type { WritingSelection, WritingSnapshot } from '@/types/writing';
import { NativeWordTools } from './NativeWordTools';
import { useFigureNotice } from './WordFigurePanel';

function nativeSource(data: WritingSnapshot | undefined, expected: WritingSnapshot): string | null {
  if (
    !data ||
    data.document.id !== expected.document.id ||
    data.document.revision !== expected.document.revision
  )
    return null;
  const source = data.native_editor;
  return source?.revision === expected.document.revision && source.file_base64
    ? source.file_base64
    : null;
}

/** What went wrong in the editor: an action, or a picture heavier than a document may carry. */
type Failure = 'action' | 'imageSize';

function NativeWordStatus({
  lng,
  ready,
  failure,
  error,
  hasData,
  hasFile,
  imageLimit,
  onRetry,
  retrying,
}: {
  lng: Language;
  ready: boolean;
  failure: Failure | null;
  error: Error | null;
  hasData: boolean;
  hasFile: boolean;
  imageLimit: number;
  onRetry: () => void;
  /** The document's read is on its way again. */
  retrying: boolean;
}) {
  const { t } = useTranslation(lng);
  if (!failure && !error && (!hasData || hasFile)) return ready ? null : <LoadingAnnouncement />;
  return (
    <div role="alert" className="rounded-lg border border-destructive/40 p-3 text-sm">
      {!ready
        ? t('writing.native.unavailable')
        : failure === 'imageSize'
          ? t('writing.insertion.imageLimit', { size: formatFileSize(imageLimit, lng) })
          : t('writing.native.actionFailed')}
      {!ready && (
        <RetryButton type="button" size="sm" className="ms-2" busy={retrying} onRetry={onRetry}>
          {t('writing.retry')}
        </RetryButton>
      )}
    </div>
  );
}

/** A single native instance survives own-save acknowledgements and preview changes. */
export default function NativeWordEditor({
  lng,
  snapshot,
  native,
  readOnly,
  onSelect,
  landing,
  onLanded,
}: {
  lng: Language;
  snapshot: WritingSnapshot;
  native: NativeWritingDraft;
  readOnly: boolean;
  onSelect: (selection: WritingSelection | null, refused?: boolean) => void;
  /** Where to show the document once this version is open: the start of what changed. */
  landing?: WritingLanding | null;
  onLanded?: () => void;
}) {
  const { t } = useTranslation(lng);
  const [opening] = useState(snapshot);
  const source = useApiQuery<WritingSnapshot>(`${WRITING_API}/${snapshot.document.id}`, {
    componentName: 'WritingNativeSource',
    config: WRITING_PRIVATE,
    params: { representation: 'native', revision: opening.document.revision },
    autoFetch: !opening.native_editor?.file_base64,
  });
  const data = source.data ?? (opening.native_editor?.file_base64 ? opening : undefined);
  const encoded = nativeSource(data, opening);
  const host = useRef<HTMLDivElement>(null),
    paper = useRef<HTMLDivElement>(null);
  const live = useRef<NativeWordSession | null>(null);
  const [session, setSession] = useState<NativeWordSession | null>(null);
  const [state, setState] = useState(EMPTY_NATIVE_STATE);
  const [failure, setFailure] = useState<Failure | null>(null);
  const { bind } = native;
  const select = useEffectEvent((value: WritingSelection | null, refused: boolean) =>
    onSelect(value, refused)
  );
  const changed = useEffectEvent(() => native.changed());
  const initialize = useEffectEvent((port: NativeWordSession) => {
    port.updateSnapshot(snapshot);
    port.setReadOnly(readOnly);
    port.fit();
  });
  useNativeWordZoom(paper, session);
  useNativeWordTouchSelection(paper, session);
  // The labels, not `t`, key the engine: a new `t` must not open the document again.
  const label = t('writing.content');
  const composition = t('writing.native.composition');
  useEffect(() => {
    const element = host.current;
    if (!element || !encoded || !data) return;
    const controller = new AbortController();
    let detach: (() => void) | undefined;
    let owned: NativeWordSession | null = null;
    const stopNaming = nameNativeSurfaces(element, label, composition);
    const open = async () =>
      mountNativeWord(element, nativeFile(encoded), data, controller.signal, {
        state: setState,
        select,
        change: changed,
        error: () => {
          if (!controller.signal.aborted) setFailure('action');
        },
      });
    void open()
      .then(port => {
        if (controller.signal.aborted) {
          port.dispose();
          return;
        }
        owned = port;
        live.current = port;
        detach = bind(port.export);
        initialize(port);
        setSession(port);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailure('action');
      });
    return () => {
      controller.abort();
      stopNaming();
      live.current = null;
      detach?.();
      owned?.dispose();
    };
  }, [data, encoded, bind, label, composition]);
  useEffect(() => {
    session?.updateSnapshot(snapshot);
  }, [session, snapshot]);
  useEffect(() => {
    session?.setReadOnly(readOnly);
  }, [session, readOnly]);
  const landed = useEffectEvent(() => onLanded?.());
  // The version an accepted proposal wrote opens on the start of what it changed.
  useEffect(() => {
    const root = paper.current;
    if (!session || !landing || !root || landing.revision !== opening.document.revision) return;
    const focus = documentMayTakeFocus(root);
    const shown = landing.place ? session.reveal(landing.place, focus) : Promise.resolve(false);
    if (!landing.place && focus) session.focus();
    // Reached or not, the landing is spent: it is never tried again on another page.
    void shown.then(landed, landed);
  }, [session, landing, opening]);
  const run = async (action: (port: NativeWordSession) => Promise<void>) => {
    const port = live.current;
    if (!port || readOnly || native.pending) return;
    setFailure(null);
    try {
      await native.perform(() => action(port));
    } catch {
      if (live.current === port) setFailure('action');
    }
  };
  const imageLimit = snapshot.word_image_byte_limit ?? 0;
  const insertImage = (file: File) => {
    if (imageLimit && file.size > imageLimit) {
      setFailure('imageSize');
      return;
    }
    if (
      !['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp', 'image/tiff'].includes(
        file.type
      )
    ) {
      setFailure('action');
      return;
    }
    void run(port => port.image(file));
  };
  const locked = readOnly || native.pending;
  // A figure LIA produced goes where it was asked for, else at the caret; it says whether the
  // picture stands in the document, so that one the editor refused is kept on hand.
  const placeFigure = async (file: File, alt: string, place: NativeImagePlace | null) => {
    const port = live.current;
    if (!port || locked) return false;
    if (imageLimit && file.size > imageLimit) {
      setFailure('imageSize');
      return false;
    }
    setFailure(null);
    try {
      await native.perform(() => port.image(file, { alt, ...(place && { at: place }) }));
      return true;
    } catch {
      return false;
    }
  };
  const { user } = useAuth();
  const { config } = useAppConfig();
  const figure = useWritingFigure({
    owner: user?.id,
    documentId: snapshot.document.id,
    place: placeFigure,
  });
  useFigureNotice(lng, figure.state);
  const askImage = (description: string) => {
    const port = live.current;
    if (!port || locked) return;
    try {
      void figure.ask({ kind: 'image', description }, port.caretPlace());
    } catch {
      // No caret stands in the text any more: the form says so, nothing is asked.
      setFailure('action');
    }
  };
  const askChart = async (request: string) => {
    const port = live.current;
    if (!port || locked) return;
    try {
      const source = await port.figureSource();
      if (live.current !== port) return;
      // A selection the chart cannot read (a header's words, cells no row holds) is said.
      if (!source) figure.refuseEmpty();
      else
        await figure.ask(
          { kind: 'chart', description: request, selection: source.selection },
          source.place
        );
    } catch {
      if (live.current === port) setFailure('action');
    }
  };
  const insertKept = () => {
    const port = live.current;
    if (!port) return;
    try {
      void figure.insertKept(port.caretPlace());
    } catch {
      setFailure('action');
    }
  };
  return (
    <div className="min-w-0 space-y-3" data-selection-assist="off">
      <NativeWordTools
        lng={lng}
        state={state}
        session={session}
        run={run}
        readOnly={locked}
        insertImage={insertImage}
        cellLimit={snapshot.word_table_cell_limit ?? 0}
        figures={{
          imageOffered: capabilityAvailable(config, 'image_generation'),
          locked,
          state: figure.state,
          hasData: state.hasData,
          onImage: askImage,
          onChart: request => void askChart(request),
          onInsertKept: insertKept,
          onDismiss: figure.dismiss,
        }}
      />
      <NativeWordStatus
        lng={lng}
        ready={session !== null}
        failure={failure}
        error={source.error}
        hasData={data !== undefined}
        hasFile={encoded !== null}
        imageLimit={imageLimit}
        onRetry={() => {
          setFailure(null);
          void source.refetch();
        }}
        retrying={source.loading || source.refreshing}
      />
      <div
        ref={paper}
        className="min-w-0 max-w-full overflow-x-auto rounded-lg bg-muted/40"
        style={{ touchAction: 'pan-x pan-y' }}
        onPasteCapture={event => {
          const file = Array.from(event.clipboardData.files).find(file =>
            file.type.startsWith('image/')
          );
          if (!file) return;
          event.preventDefault();
          event.stopPropagation();
          if (!readOnly) insertImage(file);
        }}
      >
        <div
          ref={host}
          className="writing-native-host min-h-[55svh]"
          aria-busy={!session}
          style={{ visibility: session ? 'visible' : 'hidden' }}
        />
      </div>
    </div>
  );
}
