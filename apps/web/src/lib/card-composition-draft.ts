import { cardCompositionWire, isCardActionLabel } from '@/lib/card-actions';
import { CHAT_INPUT_MAX_LENGTH } from '@/lib/constants';
import { replyDraftOf } from '@/lib/reply-context';
import type { CardCompositionDraft } from '@/types/card-actions';
import type { ReplyContextDraft } from '@/types/reply';

const PREFIX = '\u001eLIA-card-draft-v1:';
/** A draft answering one of LIA's messages (ADR-381 amendment 2026-12-11). */
const REPLY_PREFIX = '\u001eLIA-reply-draft-v1:';

/** What a stored draft holds: its words, and at most one context. */
export interface DecodedDraft {
  text?: string;
  composition?: CardCompositionDraft;
  reply?: ReplyContextDraft;
}

export function encodeCompositionDraft(text: string, composition?: CardCompositionDraft): string {
  const bounded = text.slice(0, CHAT_INPUT_MAX_LENGTH);
  return composition ? PREFIX + JSON.stringify({ ...composition, text: bounded }) : bounded;
}

/**
 * A draft that replies to one of LIA's messages, its id kept out of the words.
 *
 * @param text - What the person typed.
 * @param reply - The message they answer.
 * @returns The stored form.
 */
export function encodeReplyDraft(text: string, reply: ReplyContextDraft): string {
  return REPLY_PREFIX + JSON.stringify({ text: text.slice(0, CHAT_INPUT_MAX_LENGTH), reply });
}

export function decodeCompositionDraft(stored: string | undefined): DecodedDraft {
  if (stored?.startsWith(REPLY_PREFIX)) return decodeEnvelope(stored.slice(REPLY_PREFIX.length));
  if (!stored?.startsWith(PREFIX)) return { text: stored };
  try {
    const value: unknown = JSON.parse(stored.slice(PREFIX.length));
    return compositionEnvelope(value);
  } catch {
    return {};
  }
}

function decodeEnvelope(json: string): DecodedDraft {
  try {
    return replyEnvelope(JSON.parse(json));
  } catch {
    return {};
  }
}

function replyEnvelope(value: unknown): DecodedDraft {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return {};
  if (!('text' in value) || !('reply' in value)) return {};
  const { text } = value;
  if (typeof text !== 'string' || !text.trim() || text.length > CHAT_INPUT_MAX_LENGTH) return {};
  const reply = replyDraftOf(value.reply);
  return reply ? { text, reply } : {};
}

function compositionEnvelope(value: unknown): {
  text?: string;
  composition?: CardCompositionDraft;
} {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return {};
  if (!('text' in value) || !('label' in value) || !('selection' in value)) return {};
  if (
    typeof value.text !== 'string' ||
    !value.text.trim() ||
    value.text.length > CHAT_INPUT_MAX_LENGTH
  )
    return {};
  if (!isCardActionLabel(value.label)) return {};
  const selection = cardCompositionWire(value.selection);
  if (!selection) return {};
  const composition = { text: value.text, label: value.label, selection };
  return { text: value.text, composition };
}
