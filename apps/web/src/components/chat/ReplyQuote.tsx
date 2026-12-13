'use client';

import { useTranslation } from 'react-i18next';
import { Reply } from '@/lib/icons';
import { useAnswerPart } from '@/hooks/useAnswerPart';
import { CONVERSATION_MESSAGES } from '@/lib/answer-origins';
import { REPLY_EXCERPT_MAX_CHARS } from '@/lib/reply-context';
import { z } from '@/lib/zod';
import { useReplyThread } from '@/components/chat/reply-thread';

/**
 * What a sent message answered, as the archive stamped it (`metadata.reply_to`,
 * server `archive_metadata.with_reply_stamp`), or as the page showed it at once.
 * Tolerant of keys it does not read: a display, never a closed contract.
 */
const replyToSchema = z.object({
  version: z.literal(1),
  message_id: z.string().uuid(),
  excerpt: z.string().max(REPLY_EXCERPT_MAX_CHARS),
  written_at: z.string().optional(),
});

const QUOTE_LOOK =
  'mb-2 flex w-full min-w-0 items-start gap-1.5 rounded-lg bg-primary-foreground/15 px-2 py-1.5 ' +
  'text-left text-xs text-primary-foreground';

/**
 * On the person's bubble, what their message answered (ADR-381 amendment
 * 2026-12-11): the excerpt the archive kept, a way back to the original when the
 * thread holds it, nothing on a message that answered nothing.
 */
export function ReplyQuote({ metadata }: { metadata?: Record<string, unknown> }) {
  const { t } = useTranslation();
  const reply = useAnswerPart(replyToSchema, metadata?.reply_to, {
    ...CONVERSATION_MESSAGES,
    part: 'reply_to',
  });
  const { isLoaded, jumpTo } = useReplyThread();
  if (!reply) return null;
  const said = (
    <>
      <Reply className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
      <span className="min-w-0">
        <span className="block font-semibold">{t('chat.reply.quote_label')}</span>
        <span className="line-clamp-2 block [overflow-wrap:anywhere]">{reply.excerpt}</span>
      </span>
    </>
  );
  if (!jumpTo || !isLoaded?.(reply.message_id)) return <div className={QUOTE_LOOK}>{said}</div>;
  return (
    <button
      type="button"
      className={`${QUOTE_LOOK} transition-colors hover:bg-primary-foreground/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring`}
      onClick={() => jumpTo(reply.message_id)}
    >
      {said}
      <span className="sr-only">{t('chat.reply.go_to_original')}</span>
    </button>
  );
}
