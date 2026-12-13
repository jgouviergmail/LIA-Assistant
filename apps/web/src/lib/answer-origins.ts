/**
 * The requests several readers share, as the read door names them (ADR-411).
 *
 * A part of one of these answers is read in more than one place: each reader adds the
 * `part` that names it, so a refusal says which of them could not read its piece.
 */
import type { AnswerOrigin } from '@/lib/server-answer';

/** The chat's stream: its chunks carry the metadata of what LIA is doing. */
export const CHAT_STREAM: AnswerOrigin = { method: 'POST', endpoint: '/agents/chat/stream' };

/**
 * The archived messages of the conversation, metadata and cards included. The stream writes
 * what this route returns, so a card read inside an answer is filed here, by its `part`.
 */
export const CONVERSATION_MESSAGES: AnswerOrigin = {
  method: 'GET',
  endpoint: '/conversations/me/messages',
};

/** The world's mailbox read: its private messages, and its public part read apart. */
export const WORLD_MAILBOX_READ: AnswerOrigin = {
  method: 'POST',
  endpoint: '/world/messages/read',
};

/** The person's channel: every notice and signal the open page receives. */
export const NOTICE_STREAM: AnswerOrigin = { method: 'GET', endpoint: '/notifications/stream' };

/** One application command's status, its outcome's values included. */
export function commandStatus(commandId: string, part?: string): AnswerOrigin {
  return {
    method: 'GET',
    endpoint: `/application-commands/${encodeURIComponent(commandId)}`,
    ...(part ? { part } : {}),
  };
}
