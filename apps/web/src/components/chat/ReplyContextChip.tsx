'use client';

import { Reply, X } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import type { ReplyContextDraft } from '@/types/reply';

/**
 * The band above the composer while the person answers one of LIA's messages
 * (ADR-381 amendment 2026-12-11): the card composition's band, saying what is
 * answered, with a cross that takes it away. The words stay the person's own.
 */
export function ReplyContextChip({
  reply,
  onRemove,
}: {
  reply: ReplyContextDraft | null;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  if (!reply) return null;
  return (
    <div
      className="mb-2 flex min-w-0 items-center gap-2 rounded-lg border border-border bg-muted/50 pl-3 text-sm"
      role="group"
      aria-label={t('chat.reply.context_title')}
    >
      <Reply className="size-4 shrink-0 text-primary" aria-hidden="true" />
      <div className="min-w-0 flex-1 py-2">
        <span className="block font-medium">{t('chat.reply.context_title')}</span>
        <span className="line-clamp-2 break-words text-muted-foreground [overflow-wrap:anywhere]">
          {reply.excerpt}
        </span>
      </div>
      <button
        type="button"
        className="flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-lg hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        aria-label={t('chat.reply.remove')}
        onClick={onRemove}
      >
        <X className="size-4" aria-hidden="true" />
      </button>
    </div>
  );
}
