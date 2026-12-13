/**
 * The person's takeover of a browser page (ADR-403): what the cards, the live view and the
 * settings read and send.
 *
 * The agent stopped on a sign-in or a human check and handed the page over; its card opens a
 * live view — the page as Chromium draws it, the person's own taps, words and keys sent back.
 * What they type goes to the page only. These helpers are pure but for the door: the card's
 * shape and the socket's messages are read through it (a refusal is said, ADR-411); the
 * socket's address, a tap made a position within the frame.
 */

import { jsonText, tryReadAnswer } from '@/lib/server-answer';
import { z } from '@/lib/zod';

const takeoverReasonSchema = z.enum(['sign_in', 'human_check']);
export type TakeoverReason = z.infer<typeof takeoverReasonSchema>;

/** How a live view ended (the API's `LiveOutcome`). */
const liveOutcomeSchema = z.enum(['done', 'cancelled', 'expired', 'left', 'busy', 'lost']);
export type LiveOutcome = z.infer<typeof liveOutcomeSchema>;

/**
 * A page waiting for its person, as the answer's card shows it (never its address): the
 * server's `TakeoverCard`, read item by item through the door (`useAnswerItems`).
 */
export const takeoverCardSchema = z
  .object({
    takeover_id: z.string(),
    site: z.string(),
    reason: takeoverReasonSchema,
    expires_at: z.string(),
  })
  .strict();
export type BrowserTakeoverCard = z.infer<typeof takeoverCardSchema>;

/** What the ticket route answers. */
export interface TakeoverTicket {
  ticket: string;
  site: string;
  reason: TakeoverReason;
  expires_at: string;
}

/**
 * A message of the live view's socket: the server's `Live*Message` models, read through the
 * door (ADR-411). One the page cannot read is said under the socket and left out.
 */
const liveMessageSchema = z.discriminatedUnion('type', [
  z
    .object({ type: z.literal('frame'), data: z.string(), width: z.number(), height: z.number() })
    .strict(),
  z.object({ type: z.literal('dialog'), message: z.string() }).strict(),
  z.object({ type: z.literal('refused'), code: z.string() }).strict(),
  z.object({ type: z.literal('ended'), outcome: liveOutcomeSchema }).strict(),
]);
export type LiveViewMessage = z.infer<typeof liveMessageSchema>;

/** The socket a message comes from, named as a refusal is filed (the request that opens it). */
const LIVE_VIEW_ORIGIN = {
  method: 'GET',
  endpoint: '/browser/takeovers/live',
  part: 'live_message',
} as const;
/** The longest message the page reads from the socket: a frame stays far below it. */
const LIVE_MESSAGE_MAX_CHARS = 16 * 1024 * 1024;

/** A sign-in the person kept for one site (its cookies never leave the server). */
export interface KeptSignIn {
  id: string;
  site: string;
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
  expires_at: string;
}

export interface KeptSignInList {
  items: KeptSignIn[];
  total: number;
}

/** Where the answers carry their takeover cards (archived and live alike). */
export const TAKEOVER_METADATA_KEY = 'browser_takeovers';

/** Whether the page no longer waits (an unreadable deadline reads as past). */
export function takeoverExpired(card: Pick<BrowserTakeoverCard, 'expires_at'>, now = Date.now()) {
  const instant = new Date(card.expires_at).getTime();
  return Number.isNaN(instant) || instant <= now;
}

/** The live view's socket address, on the API's origin (the dev API serves HTTPS only). */
export function liveViewUrl(
  ticket: string,
  apiUrl: string | undefined,
  location: Pick<Location, 'protocol' | 'host'>
): string {
  const base = apiUrl
    ? apiUrl.replace(/\/+$/, '').replace(/^http/, 'ws')
    : `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}`;
  return `${base}/api/v1/browser/takeovers/live?ticket=${encodeURIComponent(ticket)}`;
}

/**
 * A socket message, read through the door: one the view cannot read is said and left out.
 *
 * @param raw - The message's data, as the socket handed it.
 * @returns The message, or null.
 */
export function parseLiveMessage(raw: unknown): LiveViewMessage | null {
  return tryReadAnswer(liveMessageSchema, jsonText(raw, LIVE_MESSAGE_MAX_CHARS), LIVE_VIEW_ORIGIN);
}

/** Where a tap landed on the shown frame, as a position within it (0..1 on each axis). */
export function tapPosition(
  clientX: number,
  clientY: number,
  box: Pick<DOMRect, 'left' | 'top' | 'width' | 'height'>
): { x: number; y: number } | null {
  if (box.width <= 0 || box.height <= 0) return null;
  const x = (clientX - box.left) / box.width;
  const y = (clientY - box.top) / box.height;
  if (x < 0 || x > 1 || y < 0 || y > 1) return null;
  return { x, y };
}

/** A size in CSS pixels the page is laid out for while the person drives. */
export interface FrameFit {
  width: number;
  height: number;
}

/** The border drawn around the picture, in CSS pixels (one on each side). */
const FRAME_BORDER = 2;
/** A box that moved by less than this, in CSS pixels, keeps the page's layout. */
export const FIT_STEP = 8;

/**
 * The size the page is laid out for (ADR-403): the box the picture is shown in, inside its
 * border, in whole CSS pixels — on a phone, a phone's page. A box with no size asks for none.
 */
export function frameFit(box: Pick<DOMRect, 'width' | 'height'>): FrameFit | null {
  const width = Math.floor(box.width) - FRAME_BORDER;
  const height = Math.floor(box.height) - FRAME_BORDER;
  return width > 0 && height > 0 ? { width, height } : null;
}

/** Whether the box moved enough to lay the page out again (a few pixels never do). */
export function fitChanged(previous: FrameFit | null, next: FrameFit): boolean {
  return (
    previous === null ||
    Math.abs(previous.width - next.width) >= FIT_STEP ||
    Math.abs(previous.height - next.height) >= FIT_STEP
  );
}
