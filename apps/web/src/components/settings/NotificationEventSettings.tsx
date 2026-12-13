'use client';

/**
 * What reaches the person for each event, channel by channel (ADR-406).
 *
 * Push (this device, the person's other devices, ntfy, Telegram), toast (a bubble in the open
 * app, on every page) and banner (the mustard strip under the header, until read) are three
 * switches each event holds on its own (decision Q2), all on by default (Q1). A row shows only
 * where the instance offers its feature (`notificationEventOffered`), the banner's column only
 * where the instance offers the banner. A switch moves at once and says it is saving (`busy`);
 * the server's row settles it, and a refusal is said.
 *
 * Switching a channel off removes the channel, never the record: the message stays in its
 * discussion and in the alerts, and what LIA spends on it does not change.
 *
 * On a phone each row puts its three switches under its words, in three equal cells named
 * above their switch, so they line up from one row to the next (owner request 2026-12-07);
 * from `sm` up they stand in columns under one header. Its title is the panel's that holds it
 * (`NotificationSettings`).
 */

import { useId } from 'react';
import { toast } from 'sonner';

import { RetryButton } from '@/components/ui/retry-button';
import { ListSkeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useAuth } from '@/hooks/useAuth';
import { switchKey, useNotificationPreferences } from '@/hooks/useNotificationPreferences';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import {
  NOTIFICATION_CHANNELS,
  NOTIFICATION_EVENT_ICONS,
  NOTIFICATION_GROUP_ICONS,
  NOTIFICATION_GROUPS,
  notificationEventOffered,
  type NotificationChannel,
  type NotificationEvent,
  type NotificationGroup,
} from '@/lib/notifications/events';
import { cn } from '@/lib/utils';
import type { EventChannels } from '@/types/notifications';

/** The columns from `sm` up: the event's words, then one per channel (literal for Tailwind). */
const COLUMNS: Record<2 | 3, string> = {
  2: 'sm:grid-cols-[minmax(0,1fr)_repeat(2,4.5rem)]',
  3: 'sm:grid-cols-[minmax(0,1fr)_repeat(3,4.5rem)]',
};

type Flip = (event: NotificationEvent, channel: NotificationChannel, enabled: boolean) => void;

export function NotificationEventSettings({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng);
  const { user } = useAuth();
  const { config } = useAppConfig();
  const grid = useNotificationPreferences();
  const { preferences } = grid;

  const flip: Flip = (event, channel, enabled) => {
    void grid.setChannel(event, channel, enabled).then(saved => {
      if (!saved) toast.error(t('notifications.grid.save_failed'));
    });
  };

  const channels: readonly NotificationChannel[] = preferences?.banner_enabled
    ? NOTIFICATION_CHANNELS
    : NOTIFICATION_CHANNELS.filter(channel => channel !== 'banner');
  const offered = (preferences?.events ?? []).filter(row =>
    notificationEventOffered(row.event, config, Boolean(user?.is_superuser))
  );

  return (
    <div aria-busy={grid.refreshing || undefined} className="space-y-4">
      <p className="text-xs text-muted-foreground">{t('notifications.grid.description')}</p>
      {!preferences && grid.loading && <ListSkeleton rows={4} label={t('common.loading')} />}
      {!preferences && grid.error && (
        <div className="flex flex-wrap items-center gap-3">
          <p role="alert" className="text-sm text-destructive">
            {t('notifications.grid.load_failed')}
          </p>
          <RetryButton busy={grid.refreshing} onRetry={() => void grid.refresh()}>
            {t('common.retry')}
          </RetryButton>
        </div>
      )}
      {NOTIFICATION_GROUPS.map(group => {
        const rows = offered.filter(row => row.group === group);
        if (rows.length === 0) return null;
        return (
          <EventGroup
            key={group}
            lng={lng}
            group={group}
            rows={rows}
            channels={channels}
            busy={grid.busy}
            flip={flip}
          />
        );
      })}
      {preferences && (
        <p className="text-xs text-muted-foreground">{t('notifications.grid.record_kept')}</p>
      )}
    </div>
  );
}

/**
 * One section of the grid, a panel of its own on the card (grounds alternate: the panel that
 * holds the grid stands on the page's ground). From `sm` up its title shares the header row
 * with the channels' names, over their columns (owner request 2026-12-07); on a phone each row
 * names its own switches.
 */
function EventGroup({
  lng,
  group,
  rows,
  channels,
  busy,
  flip,
}: {
  lng: Language;
  group: NotificationGroup;
  rows: readonly EventChannels[];
  channels: readonly NotificationChannel[];
  busy: ReadonlySet<string>;
  flip: Flip;
}) {
  const { t } = useTranslation(lng);
  const titleId = useId();
  const Icon = NOTIFICATION_GROUP_ICONS[group];
  return (
    <div
      role="group"
      aria-labelledby={titleId}
      className="min-w-0 rounded-lg border bg-card p-3 sm:p-4"
    >
      <div
        className={cn(
          'grid items-center gap-x-2 border-b pb-2',
          COLUMNS[channels.length === 3 ? 3 : 2]
        )}
      >
        <p id={titleId} className="flex min-w-0 items-center gap-2 text-sm font-semibold">
          <Icon aria-hidden="true" className="h-4 w-4 shrink-0 text-primary" />
          <span className="min-w-0 [overflow-wrap:anywhere]">
            {t(`notifications.groups.${group}`)}
          </span>
        </p>
        {channels.map(channel => (
          <span
            key={channel}
            aria-hidden="true"
            className="hidden text-center text-xs font-medium text-muted-foreground sm:block"
          >
            {t(`notifications.channels.${channel}`)}
          </span>
        ))}
      </div>
      <div className="divide-y">
        {rows.map(row => (
          <EventRow
            key={row.event}
            lng={lng}
            row={row}
            channels={channels}
            busy={busy}
            flip={flip}
          />
        ))}
      </div>
    </div>
  );
}

function EventRow({
  lng,
  row,
  channels,
  busy,
  flip,
}: {
  lng: Language;
  row: EventChannels;
  channels: readonly NotificationChannel[];
  busy: ReadonlySet<string>;
  flip: Flip;
}) {
  const { t } = useTranslation(lng);
  const labelId = useId();
  const Icon = NOTIFICATION_EVENT_ICONS[row.event];
  const title = t(`notifications.events.${row.event}.title`);
  // Nothing tells the person any more: the discussion alone keeps the message.
  const silent = channels.every(channel => !row[channel]);
  return (
    <div
      role="group"
      aria-labelledby={labelId}
      className={cn(
        'grid gap-2 py-3 sm:items-center sm:gap-x-2',
        COLUMNS[channels.length === 3 ? 3 : 2]
      )}
    >
      <div className="min-w-0">
        <p id={labelId} className="flex items-center gap-2 text-sm font-medium">
          <Icon aria-hidden="true" className="h-4 w-4 shrink-0 text-primary" />
          <span className="min-w-0 break-words">{title}</span>
        </p>
        <p className="mt-0.5 text-xs text-muted-foreground">
          {t(`notifications.events.${row.event}.hint`)}
        </p>
        {silent && <p className="mt-1 text-xs text-warning">{t('notifications.grid.all_off')}</p>}
      </div>
      {/* A phone: three equal cells on the page's ground (the section stands on the card),
          each name above its switch and pressable with it; from `sm` up the cells dissolve
          into the row's columns. */}
      <div
        className={cn(
          'grid gap-1 rounded-lg border bg-background p-1.5 sm:contents',
          channels.length === 3 ? 'grid-cols-3' : 'grid-cols-2'
        )}
      >
        {channels.map(channel => {
          const switchId = `${labelId}-${channel}`;
          return (
            <div
              key={channel}
              className="flex flex-col items-center gap-1.5 py-1 sm:block sm:py-0 sm:text-center"
            >
              <label
                htmlFor={switchId}
                aria-hidden="true"
                className="cursor-pointer text-xs font-medium text-muted-foreground sm:hidden"
              >
                {t(`notifications.channels.${channel}`)}
              </label>
              <Switch
                id={switchId}
                checked={row[channel]}
                busy={busy.has(switchKey(row.event, channel))}
                aria-label={t('notifications.grid.switch', {
                  channel: t(`notifications.channels.${channel}`),
                  event: title,
                })}
                onCheckedChange={enabled => flip(row.event, channel, enabled)}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}
