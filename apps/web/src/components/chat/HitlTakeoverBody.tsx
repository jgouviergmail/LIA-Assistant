'use client';

/**
 * A page the agent handed to the person, as a PAUSE of its task (ADR-403, ADR-059 amendment (k)).
 *
 * The task stopped on a sign-in or a human check and waits: this body of the approval card
 * names why, opens the live view, and answers for the person when the view ends — « done »
 * gives the page back and the same task goes on, with no message to type; a view the person
 * cancelled, a page past its time or gone stops the task, which says so. A dropped connection
 * answers nothing: the page still waits and the card opens it again.
 */

import { useState } from 'react';
import dynamic from 'next/dynamic';
import { useTranslation } from 'react-i18next';
import { Hand } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { useAnswerPart } from '@/hooks/useAnswerPart';
import { CHAT_STREAM } from '@/lib/answer-origins';
import { takeoverCardSchema, takeoverExpired, type LiveOutcome } from '@/lib/browser-takeover';

const PREFIX = 'chat.browser_takeover';
/** How a view ends when its page waits for the person no more: let go, past its time, gone. */
const PAGE_NO_LONGER_WAITS: ReadonlySet<LiveOutcome> = new Set(['cancelled', 'expired', 'lost']);
/** The card's content is read where it is drawn, and a refusal names this reader (ADR-411). */
const ORIGIN = { ...CHAT_STREAM, part: 'hitl_browser_takeover' } as const;

// Heavy and rare: loaded when the person takes the wheel, never with the chat.
const BrowserLiveView = dynamic(
  () => import('@/components/chat/BrowserLiveView').then(module => module.BrowserLiveView),
  { ssr: false }
);

export function HitlTakeoverBody({
  content,
  answered,
  onAction,
}: {
  /** The draft's content: the server's `TakeoverCard` (the site, never the page's address). */
  content: Record<string, unknown>;
  /** The card awaits no more (an answer is on its way, or was given): nothing more to open. */
  answered: boolean;
  /** The card's own answer door: the wire action, and the words shown as the person's. */
  onAction: (wireAction: string, labelText: string) => void;
}) {
  const { t } = useTranslation();
  const card = useAnswerPart(takeoverCardSchema, content, ORIGIN);
  const [open, setOpen] = useState(false);
  // The person gave the page back through the live view: the server saw it, and from then
  // on the page waits no more — only the answer that says so may still have to leave.
  const [gaveBack, setGaveBack] = useState(false);
  if (card === null) return null;

  const sayDone = () => onAction('confirm', t(`${PREFIX}.continue_message`, { site: card.site }));
  const onEnded = (outcome: LiveOutcome) => {
    if (outcome === 'done') {
      setOpen(false);
      setGaveBack(true);
      sayDone();
    } else if (PAGE_NO_LONGER_WAITS.has(outcome)) {
      setOpen(false);
      onAction('cancel', t('chat.hitl.actions.cancel'));
    }
  };
  const waits = !takeoverExpired(card);

  return (
    <div className="mt-2 space-y-2">
      <p className="text-xs text-muted-foreground">
        {waits ? t(`${PREFIX}.description_${card.reason}`) : t(`${PREFIX}.expired`)}
      </p>
      {waits && <p className="text-xs text-muted-foreground">{t(`${PREFIX}.privacy_note`)}</p>}
      {waits && !answered && !gaveBack && (
        <Button type="button" size="sm" onClick={() => setOpen(true)}>
          <Hand className="h-4 w-4" aria-hidden />
          {t(`${PREFIX}.open`)}
        </Button>
      )}
      {/* Its answer did not leave (the card is armed again): said again from here, never by
          reopening a page that waits no more. */}
      {gaveBack && !answered && (
        <Button type="button" size="sm" onClick={sayDone}>
          {t(`${PREFIX}.done`)}
        </Button>
      )}
      {open && <BrowserLiveView card={card} onClose={() => setOpen(false)} onEnded={onEnded} />}
    </div>
  );
}
