'use client';

import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { Reply } from '@/lib/icons';
import { ActionChipButton } from '@/components/chat/ActionChipButton';
import { isRelayedPeerMessage } from '@/components/chat/PeerMessageActions';
import { useReplyThread } from '@/components/chat/reply-thread';
import { cardSourceMessageId } from '@/lib/card-actions';
import { replyExcerpt } from '@/lib/reply-context';
import type { Message } from '@/types/chat';

const UNAVAILABLE_LOOK = 'aria-disabled:cursor-not-allowed aria-disabled:opacity-50';

/**
 * « Répondre » under one of LIA's archived answers (ADR-381 amendment 2026-12-11):
 * hands the message to the composer, which shows it above the field. It is always the
 * row's first icon, before Copy (owner request 2026-12-12). While a reply cannot be
 * sent it stays in place, says why and refuses — never removed, so no row moves when a
 * turn starts or ends. A contact's relayed message has its own Reply, which answers
 * the contact, and carries none of this one.
 */
export function ReplyButton({ message }: { message: Message }) {
  const { t } = useTranslation();
  const reason = useId();
  const { available, onReply } = useReplyThread();
  const messageId = cardSourceMessageId(message);
  if (!onReply || !messageId || !message.content.trim()) return null;
  if (isRelayedPeerMessage(message.metadata)) return null;
  const choose = () => {
    if (available) onReply({ message_id: messageId, excerpt: replyExcerpt(message.content) });
  };
  return (
    <>
      <ActionChipButton
        label={t('chat.reply.action')}
        aria-disabled={!available || undefined}
        aria-describedby={available ? undefined : reason}
        className={UNAVAILABLE_LOOK}
        onClick={choose}
      >
        <Reply className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
      </ActionChipButton>
      {!available && (
        <span id={reason} className="sr-only">
          {t('chat.reply.unavailable')}
        </span>
      )}
    </>
  );
}
