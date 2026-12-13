'use client';

/**
 * The ONE door that turns a notification into a toast (ADR-406, decision Q2): the chat's
 * sync and the companion off the chat both build their toasts here, so a reminder, a
 * proactive message or a routine's result reads the same on every page.
 *
 * Each builder honours the person's choice for the notification's event (`shown`, the
 * `toast` the server stamps on the live event and the push alike): switched off, the
 * notification still reaches the thread, the banner and the devices, only no toast shows.
 * A private subject (`sensitive_in_app_only`) never shows its words in a toast. WHERE the
 * notification landed is the caller's to say (`place`): the chat names the discussion it
 * went to when another is on screen; off the chat, « open » leads to it.
 *
 * Two listeners may hear one notification (the World page holds the companion's channel and
 * an embedded chat's): each toast is keyed by what it announces, so the second call updates
 * the first instead of stacking a twin.
 *
 * The builders' identity never changes: the notification stream reopens when a handler it
 * holds changes identity, and an event published meanwhile is lost (measured 2026-11-15).
 * They take the route handlers' own arguments (`NotificationRouteHandlers`).
 */

import { useEffect, useMemo, useRef } from 'react';
import { toast } from 'sonner';

import { useReminderSnoozeAction } from '@/hooks/useReminderSnoozeAction';
import { NOTIFICATION_PREVIEW_MAX_LENGTH, toPlainPreview } from '@/lib/notification-preview';
import type { ReminderSnoozeOffer } from '@/lib/reminder-firing';

/** A reminder's toast that offers a « later » stays long enough to be pressed. */
export const REMINDER_TOAST_WITH_ACTION_MS = 10_000;

/** A plain notification's toast. */
const NOTIFICATION_TOAST_MS = 5000;

/** Where a notification landed, as its toast says it. */
export interface ToastPlacement {
  description?: string;
  action?: { label: string; onClick: () => void };
}

/**
 * Says where a notification landed.
 *
 * @param metadata - The notification's metadata (`conversation_id` names an annex).
 * @param description - The toast's own line, when it has one.
 */
export type PlaceNotification = (
  metadata: Record<string, unknown> | undefined,
  description: string | undefined
) => ToastPlacement;

export interface NotificationToasts {
  reminder: (
    content: string,
    reminderId: string,
    offer?: ReminderSnoozeOffer,
    shown?: boolean
  ) => void;
  proactive: (
    content: string,
    targetId: string,
    metadata?: Record<string, unknown>,
    shown?: boolean
  ) => void;
  scheduled: (
    content: string,
    actionId: string,
    title: string,
    metadata?: Record<string, unknown>,
    shown?: boolean
  ) => void;
}

/**
 * Toast title + tint for a proactive push.
 * Peer notifications (Lot 7) reuse their chat-bubble tint so they read as
 * "peer" at a glance; interests title with their topic; the rest stays generic.
 * NOTE: decision_reason is internal English LLM reasoning — NOT user-facing.
 *
 * @param metadata - The notification's metadata.
 * @returns The toast's title and class.
 */
export function proactiveToastPresentation(metadata?: Record<string, unknown>): {
  message: string;
  className: string | undefined;
} {
  if (metadata?.type === 'proactive_discussion')
    return { message: '💬 LIA', className: '!bg-primary/10 !border-primary/25' };
  const isPeer =
    typeof metadata?.type === 'string' && (metadata.type as string).startsWith('proactive_peer');
  const peerName = (metadata?.sender_name ?? metadata?.peer_name) as string | undefined;
  const topic = metadata?.interest_topic as string | undefined;
  return {
    message: isPeer ? `🤝 ${peerName || 'Info'}` : topic ? `💡 ${topic}` : '💡 Info',
    className: isPeer ? '!bg-primary/10 !border-primary/25' : undefined,
  };
}

/**
 * @param place - Where a notification landed, for the page showing the toast.
 * @param timeZone - The account's display zone, for a postponed reminder's verdict.
 * @returns The three builders, stable for the hook's life.
 */
export function useNotificationToasts(
  place: PlaceNotification,
  timeZone: string | undefined
): NotificationToasts {
  const reminderSnoozeAction = useReminderSnoozeAction(timeZone);
  const placed = useRef(place);
  useEffect(() => {
    placed.current = place;
  });

  return useMemo(
    () => ({
      reminder: (content, reminderId, offer, shown = true) => {
        if (!shown) return;
        // Flattened for the toast only: the thread renders the archived row, in Main.
        // Where the toast names Main (an annex on screen, or another page), it opens Main,
        // whose bubble offers every « later »; on Main itself it offers the short one
        // (ADR-268 amendment 2026-11-16), and stays long enough to be pressed.
        const where = placed.current(undefined, undefined);
        const snooze = where.action ? undefined : reminderSnoozeAction(offer);
        toast.info(toPlainPreview(content), {
          id: `notification:reminder:${reminderId}:${offer?.firingId ?? ''}`,
          duration: snooze ? REMINDER_TOAST_WITH_ACTION_MS : NOTIFICATION_TOAST_MS,
          ...where,
          ...(snooze ? { action: snooze } : {}),
        });
      },
      proactive: (content, targetId, metadata, shown = true) => {
        if (!shown || metadata?.sensitive_in_app_only === true) return;
        const id = `notification:proactive:${targetId}`;
        if (metadata?.event === 'live_relay') {
          // The relayed turn of a DIRECT live session settled (ADR-301): its rows and the
          // rewritten closing card are in the thread.
          toast.info(content, {
            id,
            duration: NOTIFICATION_TOAST_MS,
            ...placed.current(metadata, undefined),
          });
          return;
        }
        const presentation = proactiveToastPresentation(metadata);
        toast.info(presentation.message, {
          id,
          duration: NOTIFICATION_TOAST_MS,
          className: presentation.className,
          ...placed.current(metadata, toPlainPreview(content, NOTIFICATION_PREVIEW_MAX_LENGTH)),
        });
      },
      // A routine's event carries a truncated preview for the toast; the full result is
      // the row the run archived — in the annex a run asked there answered in.
      scheduled: (content, actionId, title, metadata, shown = true) => {
        if (!shown) return;
        toast.info(title, {
          id: `notification:routine:${actionId}`,
          duration: NOTIFICATION_TOAST_MS,
          ...placed.current(metadata, toPlainPreview(content, NOTIFICATION_PREVIEW_MAX_LENGTH)),
        });
      },
    }),
    [reminderSnoozeAction]
  );
}
