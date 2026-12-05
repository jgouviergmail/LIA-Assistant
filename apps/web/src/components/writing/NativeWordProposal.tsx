'use client';

import { useEffect, useEffectEvent, useRef, useState } from 'react';
import 'superdoc/style.css';
import '@superdoc/docx-engine/style.css';
import './native-word.css';
import { Button } from '@/components/ui/button';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import type { ProposalReviewModel } from '@/hooks/useProposalReview';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { nameNativeSurfaces } from '@/lib/writing/native-open';
import { mountNativeProposal, type NativeProposalSession } from '@/lib/writing/native-proposal';

/**
 * A Word proposal in the reader, in an engine of its own: shown before, as revisions or after,
 * and edited as the person's own revisions once they choose « Modifier ». Nothing it does
 * reaches the document, which stays mounted, hidden, with its Undo and its autosave.
 */
export default function NativeWordProposal({
  lng,
  review,
}: {
  lng: Language;
  review: ProposalReviewModel;
}) {
  const { t } = useTranslation(lng);
  const material = review.review;
  const encoded = material?.native?.file_base64 ?? null;
  const host = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const [session, setSession] = useState<NativeProposalSession | null>(null);
  const opened = useRef(false);
  // The failure is the review's: the reader comes on screen to tell it, with its retry.
  const {
    attach,
    setEngine,
    epoch,
    view,
    readerFailed: failed,
    setReaderFailed: setFailed,
  } = review;
  const initialView = useEffectEvent(() => view);
  // The labels, not `t`, key the engine: a new `t` must not open the proposal again.
  const label = t('writing.review.document');
  const composition = t('writing.native.composition');
  const stamp = useEffectEvent(() => ({
    author: material?.revision_author ?? '',
    date: material?.revision_date ?? '',
    ids: material?.revision_ids ?? [],
  }));

  useEffect(() => {
    const element = host.current;
    if (!element || !encoded) return;
    const controller = new AbortController();
    let owned: NativeProposalSession | null = null;
    opened.current = false;
    setFailed(false);
    const stopNaming = nameNativeSurfaces(element, label, composition);
    void mountNativeProposal(element, encoded, stamp(), initialView(), controller.signal, {
      state: setEngine,
      error: () => {
        if (!controller.signal.aborted) setFailed(true);
      },
    })
      .then(port => {
        if (controller.signal.aborted) {
          port.dispose();
          return;
        }
        owned = port;
        port.fit();
        attach(port);
        setSession(port);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => {
      controller.abort();
      stopNaming();
      attach(null);
      setSession(null);
      owned?.dispose();
    };
  }, [encoded, epoch, attach, setEngine, setFailed, label, composition]);

  useEffect(() => {
    session?.show(view);
  }, [session, view]);

  // « Révision » opens on the first change once the engine has listed them.
  useEffect(() => {
    if (!session || opened.current || !review.engine.listed || view !== 'revision') return;
    opened.current = true;
    void session.first();
  }, [session, review.engine.listed, view]);

  return (
    // Focusable by script only: « Réessayer » goes away with the failure, the focus lands here.
    <div
      ref={frame}
      tabIndex={-1}
      className="min-w-0 space-y-3 outline-none"
      data-selection-assist="off"
    >
      {failed ? (
        <div role="alert" className="rounded-lg border border-destructive/40 p-3 text-sm">
          {t('writing.native.unavailable')}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="ms-2"
            onClick={() => {
              frame.current?.focus();
              review.remount();
            }}
          >
            {t('writing.retry')}
          </Button>
        </div>
      ) : (
        !session && <LoadingAnnouncement />
      )}
      {/* Read, never edited in place: the browser's own pinch zooms it on a phone. */}
      <div className="writing-review-palette min-w-0 max-w-full overflow-x-auto rounded-lg bg-muted/40">
        <div
          ref={host}
          className="writing-native-host min-h-[55svh]"
          aria-busy={!session}
          // Never forced visible: until it is laid out, its layer stays unseen under the document.
          style={session ? undefined : { visibility: 'hidden' }}
        />
      </div>
    </div>
  );
}
