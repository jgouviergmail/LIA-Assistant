'use client';

/**
 * The notice banner (ADR-406): the unread notifications, one at a time, under the header.
 *
 * Folded, it shows the newest: its glyph, its words on ONE line on a phone and TWO on a
 * computer (owner decision Q4), the exact number still unread, and « mark as read », which
 * shows the next. Unfolded, it reads the notice whole, browses the others, opens the
 * message in its discussion or the SMS (opening reads it), offers a reminder the toast's
 * short « later », marks all as read and leads to the alerts. Unfolded is a state of the
 * page it was unfolded on: another page shows it folded.
 *
 * Mustard in every theme and mode with near-black words: a fixed palette (`--color-notice*`,
 * the `notice` button variant), measured in `design-contrast.guard.test.ts`.
 */

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

import { gazeTargetProps } from '@/components/eyes/gaze-target';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/hooks/useAuth';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { useLocalizedRouter } from '@/hooks/useLocalizedRouter';
import { useNoticeContent, type NoticeContent } from '@/hooks/useNoticeContent';
import { useReminderSnoozeAction, type ToastAction } from '@/hooks/useReminderSnoozeAction';
import type { Language } from '@/i18n/settings';
import { timeAgoLabel } from '@/lib/briefing-utils';
import { formatNumber } from '@/lib/format';
import { MonochromeIcons } from '@/lib/icon-style-context';
import {
  AlarmClock,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  History,
} from '@/lib/icons';
import {
  NOTIFICATION_EVENT_ICONS,
  NOTIFICATION_FALLBACK_ICON,
  isNotificationEvent,
  noticeEventLabelKey,
} from '@/lib/notifications/events';
import { openNotice } from '@/lib/notifications/notice-open';
import { cn } from '@/lib/utils';
import type { Notice, NoticePage, NoticeSnooze } from '@/types/notifications';

/** Which notice the unfolded banner shows: by identity, else the one that took its place. */
export interface NoticeCursor {
  id: string | null;
  index: number;
}

/**
 * The index of the notice shown.
 *
 * A notice keeps its place while others arrive or leave; once it is gone, the one now at
 * its position shows — the next older — or the last one when it was the last.
 */
export function shownIndex(items: readonly Notice[], cursor: NoticeCursor): number {
  const kept = cursor.id === null ? -1 : items.findIndex(item => item.id === cursor.id);
  if (kept >= 0) return kept;
  return Math.max(0, Math.min(cursor.index, items.length - 1));
}

export interface NoticeBannerProps {
  lng: Language;
  /** The newest unread notices and their exact total (never empty here). */
  page: NoticePage;
  /** Whether the SMS route is mounted: an SMS notice opens only then. */
  smsOffered: boolean;
  dismiss: (notice: Notice) => Promise<boolean>;
  dismissAll: () => Promise<boolean>;
  /** Say what a press did to a screen reader (the slot's live region, which outlives us). */
  say: (words: string) => void;
}

export function NoticeBanner({
  lng,
  page,
  smsOffered,
  dismiss,
  dismissAll,
  say,
}: NoticeBannerProps) {
  const { t } = useTranslation();
  const router = useLocalizedRouter();
  const pathname = usePathname() ?? '';
  const [openOn, setOpenOn] = useState<string | null>(null);
  const [cursor, setCursor] = useState<NoticeCursor>({ id: null, index: 0 });
  const section = useRef<HTMLElement>(null);
  const panelId = useId();
  useHandOnLeave(section);

  const expanded = openOn === pathname;
  const items = page.items;
  const index = expanded ? shownIndex(items, cursor) : 0;
  const notice = items[index];
  const content = useNoticeContent(notice, expanded, smsOffered);

  const toggle = () => {
    setOpenOn(expanded ? null : pathname);
    setCursor({ id: items[0].id, index: 0 });
  };
  const show = (at: number) => setCursor({ id: items[at].id, index: at });
  const markRead = async (target: Notice, announce: boolean) => {
    // The one now at its place shows next.
    setCursor({ id: null, index });
    if (!(await dismiss(target))) {
      toast.error(t('notices.dismiss_failed'));
      return;
    }
    if (!announce) return;
    const left = page.total - 1;
    say(left > 0 ? t('notices.dismissed_remaining', { count: left }) : t('notices.dismissed_last'));
  };
  const markAllRead = async () => {
    setOpenOn(null);
    if (await dismissAll()) say(t('notices.dismissed_all'));
    else toast.error(t('notices.dismiss_failed'));
  };
  const open = () => {
    setOpenOn(null);
    openNotice(notice, router.push);
    // Opening reads it: the message stays where it was, the banner lets it go.
    void markRead(notice, false);
  };
  const canOpen = notice.target.kind === 'chat' || smsOffered;

  return (
    // A filled, coloured surface draws its glyphs in its words' colour (owner rule
    // 2026-11-11): Fluent's fixed hues would sit on the mustard under the contrast floor.
    <MonochromeIcons>
      <section
        ref={section}
        aria-label={t('notices.region', { count: page.total })}
        {...gazeTargetProps('notification')}
        className="rounded-lg border border-notice-edge bg-notice text-notice-foreground shadow-sm"
      >
        <div className="flex items-center gap-1.5 p-1.5 sm:gap-2">
          <Button
            variant="notice"
            aria-expanded={expanded}
            aria-controls={expanded ? panelId : undefined}
            onClick={toggle}
            className="h-auto min-h-10 min-w-0 flex-1 justify-start gap-2 whitespace-normal px-2 py-1.5 text-left font-normal"
          >
            <NoticeHeadline notice={notice} content={content} expanded={expanded} />
            <ChevronDown
              aria-hidden="true"
              className={cn('motion-safe:transition-transform', expanded && 'rotate-180')}
            />
          </Button>
          <span
            aria-hidden="true"
            className="min-w-6 shrink-0 rounded-full bg-notice-foreground px-1.5 py-0.5 text-center text-xs font-semibold tabular-nums text-notice"
          >
            {formatNumber(page.total, lng)}
          </span>
          <Button
            variant="notice"
            size="icon"
            aria-label={t('notices.dismiss')}
            title={t('notices.dismiss')}
            onClick={() => void markRead(notice, true)}
          >
            <Check aria-hidden="true" />
          </Button>
        </div>
        {expanded && (
          <div id={panelId} className="border-t border-notice-edge px-3 pb-3 pt-2">
            {items.length > 1 && (
              <NoticeBrowse
                lng={lng}
                index={index}
                loaded={items.length}
                total={page.total}
                show={show}
              />
            )}
            {content.title && <p className="text-sm font-semibold">{content.title}</p>}
            <p className="mt-1 max-h-[40dvh] overflow-y-auto whitespace-pre-line break-words text-sm">
              {content.text}
              {content.truncated ? '…' : ''}
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {canOpen && (
                <Button
                  size="sm"
                  variant="notice"
                  onClick={open}
                  className="bg-notice-foreground text-notice hover:bg-notice-foreground/90 hover:text-notice"
                >
                  <ExternalLink aria-hidden="true" />
                  {t('notices.open')}
                </Button>
              )}
              {notice.snooze && (
                // Keyed: the button of another notice is another button, and the one that
                // leaves holding the keyboard hands it on.
                <NoticeLater
                  key={notice.id}
                  snooze={notice.snooze}
                  onPostponed={() => void markRead(notice, true)}
                />
              )}
              <span className="ms-auto flex flex-wrap items-center gap-2">
                <Button size="sm" variant="notice" onClick={() => void markAllRead()}>
                  <CheckCheck aria-hidden="true" />
                  {t('notices.dismiss_all')}
                </Button>
                <Button size="sm" variant="notice" asChild>
                  <Link href={`/${lng}/dashboard/notifications`}>
                    <History aria-hidden="true" />
                    {t('notices.history')}
                  </Link>
                </Button>
              </span>
            </div>
          </div>
        )}
      </section>
    </MonochromeIcons>
  );
}

/** The toggle's words: folded, the notice itself; unfolded, what it is and when. */
function NoticeHeadline({
  notice,
  content,
  expanded,
}: {
  notice: Notice;
  content: NoticeContent;
  expanded: boolean;
}) {
  const { t } = useTranslation();
  const Icon = isNotificationEvent(notice.event)
    ? NOTIFICATION_EVENT_ICONS[notice.event]
    : NOTIFICATION_FALLBACK_ICON;
  const label = t(noticeEventLabelKey(notice.event));
  return (
    <>
      <Icon aria-hidden="true" />
      {expanded ? (
        <span className="min-w-0 flex-1 font-semibold">
          {label}
          <span className="font-normal text-notice-muted">
            {' · '}
            <time dateTime={notice.created_at}>{timeAgoLabel(t, notice.created_at)}</time>
          </span>
        </span>
      ) : (
        <span className="min-w-0 flex-1 break-words line-clamp-1 md:line-clamp-2">
          <span className="sr-only">{label} : </span>
          {content.title && <span className="font-semibold">{content.title} · </span>}
          {content.text}
        </span>
      )}
    </>
  );
}

/** « 2 of 5 » between the previous and the next notice. */
function NoticeBrowse({
  lng,
  index,
  loaded,
  total,
  show,
}: {
  lng: Language;
  index: number;
  loaded: number;
  total: number;
  show: (at: number) => void;
}) {
  const { t } = useTranslation();
  const bar = useRef<HTMLDivElement>(null);
  useHandOnLeave(bar);
  return (
    <div ref={bar} className="mb-1 flex items-center justify-end gap-1 text-xs text-notice-muted">
      <Button
        variant="notice"
        size="icon-sm"
        aria-label={t('notices.previous')}
        disabled={index === 0}
        onClick={() => show(index - 1)}
      >
        <ChevronLeft aria-hidden="true" />
      </Button>
      <span className="tabular-nums">
        {t('notices.position', {
          position: formatNumber(index + 1, lng),
          total: formatNumber(total, lng),
        })}
      </span>
      <Button
        variant="notice"
        size="icon-sm"
        aria-label={t('notices.next')}
        disabled={index >= loaded - 1}
        onClick={() => show(index + 1)}
      >
        <ChevronRight aria-hidden="true" />
      </Button>
    </div>
  );
}

/** A reminder's short « later », as its toast offers it; the notice leaves once postponed. */
function NoticeLater({ snooze, onPostponed }: { snooze: NoticeSnooze; onPostponed: () => void }) {
  const { user } = useAuth();
  const build = useReminderSnoozeAction(user?.timezone ?? undefined);
  const button = useRef<HTMLButtonElement>(null);
  useHandOnLeave(button);
  const [pressing, setPressing] = useState(false);
  const action: ToastAction | undefined = build({
    firingId: snooze.firing_id,
    shortMinutes: snooze.short_minutes,
  });
  if (!action) return null;
  const press = async () => {
    setPressing(true);
    try {
      if (await action.onClick()) onPostponed();
    } finally {
      setPressing(false);
    }
  };
  return (
    <Button
      ref={button}
      size="sm"
      variant="notice"
      isLoading={pressing}
      onClick={() => void press()}
      className="border border-notice-edge"
    >
      <AlarmClock aria-hidden="true" />
      {action.label}
    </Button>
  );
}
