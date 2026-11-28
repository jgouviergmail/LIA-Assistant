'use client';

/**
 * The reminders a person sets from the TV guide, owned by the guide's panel: a dialog
 * closed while a reminder is being created never loses it (its answer still lands, and
 * the broadcast reopened says it), and a broadcast whose reminder is on its way is never
 * asked twice.
 *
 * A reminder rings the section's published lead before the start
 * (`reminder_lead_minutes`). It travels as its exact instant: on the night the clocks go
 * back, a wall time names two instants and an instant one (ADR-380); the reminders'
 * service keeps it as a wall time on the person's clock, which follows them (owner
 * decision Q4). Its words are in their language, its hour on their clock. A press too
 * close to the start (the page's clock moves by steps) is said, never armed in the past.
 */

import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { useAuth } from '@/hooks/useAuth';
import type { BroadcastRef } from '@/hooks/useMedia';
import { useReminderCreation } from '@/hooks/useReminders';
import { languageOf } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import { guideTime } from '@/lib/media/format';
import type { TvBroadcast } from '@/types/media';

const MINUTE_MS = 60_000;

/** When the reminder of a broadcast rings: its start, less the section's lead. */
export function reminderInstant(startIso: string, leadMinutes: number): number {
  return Date.parse(startIso) - leadMinutes * MINUTE_MS;
}

/** A broadcast named once, whatever the spelling of its start (its channel, its instant). */
export function broadcastKey(ref: BroadcastRef): string {
  return `${ref.channel}|${Date.parse(ref.start)}`;
}

export function useBroadcastReminders(lead: number | null, nowMs: number) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const { user } = useAuth();
  const zone = accountTimezone(user);
  const { create } = useReminderCreation();
  // What was set from this page, by broadcast: when it rings (the API's instant).
  const [set, setSet] = useState<ReadonlyMap<string, string>>(() => new Map());
  const [busy, setBusy] = useState<ReadonlySet<string>>(() => new Set());
  // Read at once: a second press before a render must find the first on its way.
  const inFlight = useRef(new Set<string>());

  const settle = (key: string) => {
    inFlight.current.delete(key);
    setBusy(current => {
      const next = new Set(current);
      next.delete(key);
      return next;
    });
  };

  const remind = async (ref: BroadcastRef, broadcast: TvBroadcast, channelName: string) => {
    const key = broadcastKey(ref);
    if (lead === null || inFlight.current.has(key)) return;
    const ringsAt = reminderInstant(broadcast.start_at, lead);
    if (ringsAt <= Date.now()) {
      toast.error(t('media.tv.reminder.too_late'));
      return;
    }
    inFlight.current.add(key);
    setBusy(current => new Set(current).add(key));
    const content = t('media.tv.reminder.content', {
      title: broadcast.title,
      channel: channelName,
      time: guideTime(broadcast.start_at, lang, zone),
    });
    try {
      const created = await create({
        content,
        original_message: content,
        trigger_at: new Date(ringsAt).toISOString(),
      });
      if (created) setSet(current => new Map(current).set(key, created.trigger_at));
    } catch {
      toast.error(t('media.tv.reminder.failed'));
    } finally {
      settle(key);
    }
  };

  return {
    /** The section's published lead, in minutes; `null` until the choices are read. */
    lead,
    nowMs,
    /** The person's own zone: a reminder rings on their clock. */
    zone,
    /** When the reminder set from this page for a broadcast rings, or `null`. */
    remindedAt: (ref: BroadcastRef): string | null => set.get(broadcastKey(ref)) ?? null,
    /** Whether a broadcast's reminder is on its way. */
    busy: (ref: BroadcastRef): boolean => busy.has(broadcastKey(ref)),
    remind,
  };
}

export type BroadcastReminders = ReturnType<typeof useBroadcastReminders>;
