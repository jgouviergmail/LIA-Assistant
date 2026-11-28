'use client';

import { useEffect, useEffectEvent, useRef, useState } from 'react';
import type { ProposalReviewModel } from '@/hooks/useProposalReview';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { TextProposalSession } from '@/lib/writing/text-proposal';
import './text-proposal.css';

/**
 * A text or Markdown proposal in the reader, in an editor of its own: shown before, with its
 * changes or after, and edited by the person once they choose « Modifier ». The document stays
 * mounted, hidden, with its Undo and its autosave; nothing typed here reaches it before an
 * acceptance.
 */
export default function TextProposalReader({
  lng,
  review,
}: {
  lng: Language;
  review: ProposalReviewModel;
}) {
  const { t } = useTranslation(lng);
  const host = useRef<HTMLDivElement>(null);
  const [session, setSession] = useState<TextProposalSession | null>(null);
  const opened = useRef(false);
  const initial = review.review?.initial ?? null;
  const final = review.review?.final ?? null;
  const { attach, setEngine, epoch, view } = review;
  const initialView = useEffectEvent(() => view);
  // The label, not `t`, keys the editor: a new `t` must not open the proposal again.
  const label = t('writing.review.document');

  useEffect(() => {
    const element = host.current;
    if (!element || initial === null || final === null) return;
    opened.current = false;
    const port = new TextProposalSession(element, { initial, final }, label, setEngine);
    port.show(initialView());
    attach(port);
    setSession(port);
    return () => {
      attach(null);
      setSession(null);
      port.dispose();
    };
  }, [initial, final, epoch, attach, setEngine, label]);

  useEffect(() => {
    session?.show(view);
  }, [session, view]);

  // « Révision » opens on the first change.
  useEffect(() => {
    if (!session || opened.current || view !== 'revision') return;
    opened.current = true;
    void session.first();
  }, [session, view]);

  return (
    <div
      ref={host}
      className="writing-text-proposal min-h-[54svh] min-w-0 rounded-lg border bg-background"
      data-selection-assist="off"
    />
  );
}
