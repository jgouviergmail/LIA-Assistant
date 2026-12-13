/**
 * What the chat composer opens with — one priority, tested (ADR-210).
 *
 * The `?draft=` deep link wins (onboarding volet B / briefing intents), then a
 * REPLAYED intent (a consumed `?intent=` the browser resurrected — rule 4 in
 * `useDeepLinkParams`; shown as a draft so the arrival stays visible instead
 * of silently doing nothing: the persisted draft was read BEFORE the arrival
 * effect saved this text), then the persisted per-user draft (UXR Lot 2, A7).
 * Returns undefined when none applies so the input keeps its default empty
 * state. Never auto-sent.
 */

/** The single method this module needs from Next's ReadonlyURLSearchParams. */
import type { CardCompositionDraft } from '@/types/card-actions';
import type { ReplyContextDraft } from '@/types/reply';

interface SearchParamsLike {
  get(name: string): string | null;
}

/** A newly chosen task starts without an older card's execution selection. */
export function resolveInitialComposition(
  composition: CardCompositionDraft | undefined,
  embedded: boolean | undefined,
  openingDraft: string | undefined
): CardCompositionDraft | undefined {
  return embedded && openingDraft !== undefined ? undefined : composition;
}

/**
 * The reply a stored draft answers, restored only beside the words it was saved
 * with (ADR-381 amendment 2026-12-11): a deep link's text answers nothing.
 *
 * @param reply - The reply the stored draft carries.
 * @param draftText - The stored draft's words.
 * @param initialMessage - What the composer opens with.
 * @param embedded - Whether the chat is embedded in another surface.
 * @param openingDraft - The task an embedded chat was opened for, if any.
 * @returns The reply, or undefined.
 */
export function resolveInitialReply(
  reply: ReplyContextDraft | undefined,
  draftText: string | undefined,
  initialMessage: string | undefined,
  embedded: boolean | undefined,
  openingDraft: string | undefined
): ReplyContextDraft | undefined {
  if (embedded && openingDraft !== undefined) return undefined;
  return reply && draftText === initialMessage ? reply : undefined;
}

/**
 * Resolve the chat input's initial text.
 *
 * @param searchParams - The page's live search params (or null before hydration).
 * @param storedDraft - The persisted per-user draft, read once at mount.
 * @param replayedIntent - A resurrected intent degraded to a draft ('' = none).
 * @returns The initial composer text, or undefined for the default empty state.
 */
export function resolveInitialMessage(
  searchParams: SearchParamsLike | null,
  storedDraft: string | undefined,
  replayedIntent: string,
  embedded = false,
  openingDraft?: string
): string | undefined {
  if (embedded) return openingDraft ?? storedDraft;
  const draft = searchParams?.get('draft');
  if (draft && draft.trim()) return draft;
  if (replayedIntent) return replayedIntent;
  return storedDraft;
}
