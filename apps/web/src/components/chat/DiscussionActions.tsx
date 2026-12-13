'use client';

import { useRef, useState } from 'react';
import { Clock3, MessageSquareOff, ThumbsUp, CircleHelp } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { useAnswerPart } from '@/hooks/useAnswerPart';
import { useAuth } from '@/hooks/useAuth';
import { useApiMutation } from '@/hooks/useApiMutation';
import { CONVERSATION_MESSAGES } from '@/lib/answer-origins';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { publishApplicationResources } from '@/lib/application-resources';
import { readAnswer } from '@/lib/server-answer';
import { ActionChipButton } from '@/components/chat/ActionChipButton';
import { z } from '@/lib/zod';
import {
  discussionFeedbackSchema,
  discussionOpeningSchema,
  type DiscussionFeedback,
} from '@/types/proactive-discussions';

const choices = [
  { key: 'useful', icon: ThumbsUp },
  { key: 'not_now', icon: Clock3 },
  { key: 'avoid_topic', icon: MessageSquareOff },
  { key: 'incorrect', icon: CircleHelp },
] as const;

/** An opening LIA published names its discussion: without it, no answer can be filed. */
const openingIdentity = z.object({ discussion_id: z.string().uuid() });
/** The pause the opening's « not now » promises, written when it was published. */
const pauseHoursSchema = z.number().int().positive();

/**
 * The answers an opening offers, its metadata read through the door. Each piece is read
 * alone: a feedback or a pause the page cannot read is said, and the answers stay offered.
 * Replying to it is the Reply every archived answer carries (ADR-381 amendment
 * 2026-12-11), which follows these answers at the row's end.
 */
export function DiscussionActions({ metadata }: { metadata: Record<string, unknown> | undefined }) {
  const { user } = useAuth();
  const opening = metadata?.type === 'proactive_discussion' ? metadata : undefined;
  const identity = useAnswerPart(openingIdentity, opening, {
    ...CONVERSATION_MESSAGES,
    part: 'discussion_opening',
  });
  const recorded = useAnswerPart(discussionFeedbackSchema, opening?.discussion_feedback, {
    ...CONVERSATION_MESSAGES,
    part: 'discussion_feedback',
  });
  const pauseHours = useAnswerPart(pauseHoursSchema, opening?.discussion_pause_hours, {
    ...CONVERSATION_MESSAGES,
    part: 'discussion_pause',
  });
  if (!identity) return null;
  return (
    <DiscussionFeedbackActions
      key={`${user?.id ?? 'signed-out'}:${identity.discussion_id}:${recorded ?? 'none'}`}
      openingId={identity.discussion_id}
      recorded={recorded}
      pauseHours={pauseHours}
    />
  );
}

/**
 * The answers a discussion LIA opened offers: the bubble row's own chips, a shade
 * deeper so they read as this discussion's, never as a new kind of control.
 */
function DiscussionFeedbackActions({
  openingId,
  recorded,
  pauseHours,
}: {
  openingId: string;
  recorded: DiscussionFeedback | null;
  pauseHours: number | null;
}) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { isCurrent } = useApplicationAccountLifetime(user?.id);
  const [receipt, setReceipt] = useState<DiscussionFeedback | null>(recorded);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const locked = useRef(false);
  const { mutate } = useApiMutation<object, unknown>({
    method: 'POST',
    componentName: 'DiscussionActions',
    retainResponse: false,
  });
  async function submit(feedback: DiscussionFeedback) {
    // The guard, not the attribute, prevents a second answer: a control the click
    // just landed on is never disabled (it would drop the keyboard user's focus).
    if (locked.current || receipt !== null || !isCurrent()) return;
    locked.current = true;
    setBusy(true);
    setFailed(false);
    try {
      const endpoint = `/proactive-discussions/openings/${openingId}/feedback`;
      const result = readAnswer(
        discussionOpeningSchema,
        await mutate(endpoint, { feedback, expected_feedback: receipt }),
        { method: 'POST', endpoint }
      );
      if (result.id !== openingId || result.feedback !== feedback)
        throw new Error('Invalid discussion receipt');
      if (isCurrent()) {
        setReceipt(result.feedback);
        if (user?.id) publishApplicationResources(user.id, new Set(['proactive_discussions']));
      }
    } catch {
      if (isCurrent()) setFailed(true);
    } finally {
      locked.current = false;
      if (isCurrent()) setBusy(false);
    }
  }
  const answered = busy || receipt !== null;
  return (
    // At the RIGHT end of the bubble's actions (owner decision 2026-10-24,
    // replacing the line of its own of 2026-10-21): in the row's flex-wrap,
    // `ml-auto` takes the free space, so the answers share the actions' line
    // when there is room and wrap as one right-aligned block when there is not.
    <span className="ml-auto flex flex-wrap items-center justify-end gap-1" aria-busy={busy}>
      {choices.map(({ key, icon: Icon }) => {
        const label =
          key !== 'not_now'
            ? t(`discussions.feedback.${key}`)
            : pauseHours === null
              ? t('discussions.feedback.not_now_plain')
              : t('discussions.feedback.not_now', { hours: pauseHours });
        const chosen = receipt === key;
        return (
          <ActionChipButton
            key={key}
            tone="deeper"
            label={label}
            aria-pressed={chosen}
            aria-disabled={answered}
            className={answered ? 'cursor-default' : undefined}
            onClick={() => void submit(key)}
          >
            <Icon
              className={`h-3.5 w-3.5 ${chosen ? 'text-primary' : 'text-muted-foreground'}`}
              aria-hidden="true"
            />
          </ActionChipButton>
        );
      })}
      {failed && (
        <span role="alert" className="text-xs text-destructive">
          {t('discussions.feedback.error')}
        </span>
      )}
      {receipt && (
        <span role="status" className="sr-only">
          {t('discussions.feedback.saved')}
        </span>
      )}
    </span>
  );
}
