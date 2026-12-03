'use client';

/**
 * What a person can do with a broadcast: be reminded of it, put it in their calendar.
 *
 * « Remind me » asks the guide's panel for a NATIVE reminder (`use-broadcast-reminders.ts`,
 * which owns it beyond this dialog). A broadcast starting within the lead offers none; a
 * reminder set says when it rings in place of the button — on the person's clock, its
 * zone named when it is not the guide's — through a status always on the page, so that it
 * is announced, and the button hands the keyboard to the next control as it leaves.
 *
 * « Add to my calendar » hands the event to the calendar tool's editor, on the person's
 * clock: the person saves it there, nothing is written from this page (the tool says
 * itself when no calendar is connected).
 */

import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { focusKeyProps, useFocusKeeper } from '@/hooks/useFocusKeeper';
import { useHandoffNavigation } from '@/hooks/useHandoff';
import { BellRing, CalendarPlus, CircleCheck } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import { guideTime, sameWallClock, zoneName } from '@/lib/media/format';
import { instantToWall } from '@/lib/workbench/calendar/zoned';
import type { TvBroadcast } from '@/types/media';
import { reminderInstant } from './use-broadcast-reminders';

/** What a reminder set says: when it rings, on the person's clock, named when not the guide's. */
function reminderWords(
  t: ReturnType<typeof useTranslation>['t'],
  lang: ReturnType<typeof languageOf>,
  at: string,
  lead: number,
  personZone: string,
  guideZone: string | null
): string {
  const when = new Date(at);
  const time = guideTime(at, lang, personZone);
  // A reminder set to ring as the programme starts says so, never « 0 min before ».
  const atStart = lead === 0;
  if (guideZone === null || sameWallClock(guideZone, personZone, when)) {
    return atStart
      ? t('media.tv.reminder.set_at_start', { time })
      : t('media.tv.reminder.set', { time, minutes: lead });
  }
  const zone = zoneName(personZone, lang, when);
  return atStart
    ? t('media.tv.reminder.set_at_start_zone', { time, zone })
    : t('media.tv.reminder.set_zone', { time, zone, minutes: lead });
}

interface TvBroadcastActionsProps {
  broadcast: TvBroadcast;
  channelName: string;
  /** What it is about, the whole description once read: the calendar event's text. */
  description: string | null;
  /** The guide's zone (the dialog's hours are on it); `null` when unknown. */
  guideZone: string | null;
  /** The section's published lead, in minutes; `null` until the choices are read. */
  lead: number | null;
  nowMs: number;
  /** The person's own zone: the reminder and the calendar are on their clock. */
  personZone: string;
  /** When the reminder set from this page for this broadcast rings (its instant), or `null`. */
  remindedAt: string | null;
  /** Its reminder is on its way. */
  busy: boolean;
  onRemind: () => void;
}

export function TvBroadcastActions({
  broadcast,
  channelName,
  description,
  guideZone,
  lead,
  nowMs,
  personZone,
  remindedAt,
  busy,
  onRemind,
}: TvBroadcastActionsProps) {
  const { t, i18n } = useTranslation();
  const actions = useRef<HTMLDivElement>(null);
  // Restore during the owner's commit, before the dialog's focus trap observes removal.
  useFocusKeeper(actions);
  const lang = languageOf(i18n.language);
  const handOff = useHandoffNavigation(lang);
  const canRemind = lead !== null && reminderInstant(broadcast.start_at, lead) > nowMs;

  const addToCalendar = () => {
    const start = instantToWall(new Date(broadcast.start_at), personZone);
    const end = instantToWall(new Date(broadcast.stop_at), personZone);
    const text = description ?? '';
    handOff({
      kind: 'event',
      summary: broadcast.title,
      description: text,
      proposal: {
        summary: broadcast.title,
        start_date: start.date,
        start_time: start.time,
        end_date: end.date,
        end_time: end.time,
        all_day: false,
        location: channelName,
        description: text,
        attendees: [],
        repeat: 'none',
        conference: false,
      },
    });
  };

  return (
    // On a phone the two actions share the sheet's width, in reach of a thumb.
    <div
      ref={actions}
      className="flex flex-wrap items-center gap-2 [&>button]:flex-1 sm:[&>button]:flex-none"
    >
      {/* Always on the page, so that what it says once a reminder is set is announced. */}
      <p
        role="status"
        className={
          remindedAt !== null && lead !== null
            ? 'inline-flex min-h-10 items-center gap-2 text-sm'
            : 'sr-only'
        }
      >
        {remindedAt !== null && lead !== null ? (
          <>
            <CircleCheck className="h-4 w-4 shrink-0 text-success" aria-hidden="true" />
            {reminderWords(t, lang, remindedAt, lead, personZone, guideZone)}
          </>
        ) : null}
      </p>
      {remindedAt === null && (canRemind || busy) ? (
        <Button
          {...focusKeyProps('broadcast-action', 'remind')}
          isLoading={busy}
          onClick={onRemind}
        >
          <BellRing aria-hidden="true" />
          {t('media.tv.reminder.remind')}
        </Button>
      ) : null}
      <Button
        {...focusKeyProps('broadcast-action', 'calendar')}
        variant="outline"
        onClick={addToCalendar}
      >
        <CalendarPlus aria-hidden="true" />
        {t('media.tv.calendar.add')}
      </Button>
    </div>
  );
}
