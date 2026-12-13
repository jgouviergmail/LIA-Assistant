'use client';

/**
 * The page an earlier answer handed to the person (ADR-403), as the history keeps it.
 *
 * A takeover is a pause of its task: the approval card opens the live view, and the task goes
 * on when the person is done (`HitlTakeoverBody`, ADR-059 amendment (k)). An answer archived
 * before that carries its card here. A page waited for minutes and an archive lasts: the card
 * names the site and why, never the address, and says the page waits no more.
 */

import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { LockKeyhole, ShieldCheck } from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { useAnswerItems } from '@/hooks/useAnswerPart';
import { CONVERSATION_MESSAGES } from '@/lib/answer-origins';
import {
  TAKEOVER_METADATA_KEY,
  takeoverCardSchema,
  type BrowserTakeoverCard,
} from '@/lib/browser-takeover';

const PREFIX = 'chat.browser_takeover';

/** The cards an answer carries — nothing without takeovers (hotspot CC rule). */
export function BrowserTakeoverCards({ metadata }: { metadata: unknown }) {
  // A card the page cannot read is said and left out: the others are still drawn.
  const carried =
    typeof metadata === 'object' && metadata !== null && TAKEOVER_METADATA_KEY in metadata
      ? metadata[TAKEOVER_METADATA_KEY]
      : undefined;
  const cards = useAnswerItems(takeoverCardSchema, carried, {
    ...CONVERSATION_MESSAGES,
    part: TAKEOVER_METADATA_KEY,
  });
  if (cards.length === 0) return null;
  return (
    <div className="mt-3 space-y-2">
      {cards.map(card => (
        <TakeoverCard key={card.takeover_id} card={card} />
      ))}
    </div>
  );
}

function TakeoverCard({ card }: { card: BrowserTakeoverCard }) {
  const { t } = useTranslation();
  const titleId = useId();
  const Icon = card.reason === 'sign_in' ? LockKeyhole : ShieldCheck;

  return (
    <section
      aria-labelledby={titleId}
      data-testid="browser-takeover-card"
      className="mx-auto w-full max-w-[512px] space-y-1 rounded-lg border bg-card p-3"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h3 id={titleId} className="flex min-w-0 items-center gap-2 text-sm font-semibold">
          <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden />
          <span className="min-w-0 break-words">{t(`${PREFIX}.title`, { site: card.site })}</span>
        </h3>
        {/* Grey: the page waits no more (a grey badge says inactive, nothing else). */}
        <Badge variant="secondary" className="text-xs">
          {t(`${PREFIX}.reason_${card.reason}`)}
        </Badge>
      </div>
      <p className="text-sm text-muted-foreground">{t(`${PREFIX}.expired`)}</p>
    </section>
  );
}
