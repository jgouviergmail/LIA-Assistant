/**
 * The events LIA notifies a person about, as the web draws them (ADR-406).
 *
 * The backend registry (`domains/shared/notification_events.py`) is the authority: the order,
 * the groups and the members here are held equal to it by
 * `test_notification_events_frontend_sync.py`. Each event has the channels the person
 * switches — push, toast, banner, and an e-mail where the account has a mailbox for LIA —
 * and a Lucide glyph (chrome, never a card's Material symbol). An event is offered only
 * where the instance offers its feature:
 * the grid never shows a row the person could not receive (gate-keeper, ADR-061).
 */

import type { AppConfig } from '@/hooks/useAppConfig';
import { capabilityAvailable } from '@/lib/capability-availability';
import { capabilityEnabled } from '@/lib/capability-state';
import {
  Bell,
  CalendarClock,
  Clapperboard,
  ClipboardList,
  CloudLightning,
  MessageSquareText,
  MessagesSquare,
  PhoneCall,
  Plug,
  ShieldAlert,
  Siren,
  Sparkles,
  SquareKanban,
  Star,
  Users,
  type LucideIcon,
} from '@/lib/icons';
import { mediaAvailable } from '@/lib/media/availability';
import { meetingsAvailable } from '@/lib/meetings/availability';
import { peersAvailable } from '@/lib/peers/image-share';
import { smsAvailable } from '@/lib/sms/availability';
import { workboardAvailable } from '@/lib/workboard/availability';

/** Every event, in the grid's order (the backend's `EVENT_SPECS`). */
export const NOTIFICATION_EVENTS = [
  'heartbeat',
  'interest',
  'discussion',
  'reminder',
  'routine',
  'weather_alert',
  'media_airing',
  'sms',
  'peers',
  'phone_call',
  'workboard',
  'meeting',
  'mcp_contract',
  'incident',
] as const;

export type NotificationEvent = (typeof NOTIFICATION_EVENTS)[number];

/** The grid's sections, in order. */
export const NOTIFICATION_GROUPS = [
  'initiative',
  'scheduled',
  'messages',
  'work',
  'administration',
] as const;

export type NotificationGroup = (typeof NOTIFICATION_GROUPS)[number];

/** The glyph heading each section of the grid. */
export const NOTIFICATION_GROUP_ICONS: Record<NotificationGroup, LucideIcon> = {
  initiative: Sparkles,
  scheduled: CalendarClock,
  messages: MessagesSquare,
  work: SquareKanban,
  administration: ShieldAlert,
};

/**
 * The ways a notification reaches the person, each switched on its own. The e-mail is LIA's
 * own mailbox writing to the account's address: off until switched on, and offered only
 * while the account has that mailbox (`NotificationPreferences.email_available`).
 */
export const NOTIFICATION_CHANNELS = ['push', 'toast', 'banner', 'email'] as const;

export type NotificationChannel = (typeof NOTIFICATION_CHANNELS)[number];

/** The glyph each event wears in the banner and the grid. */
export const NOTIFICATION_EVENT_ICONS: Record<NotificationEvent, LucideIcon> = {
  heartbeat: Sparkles,
  interest: Star,
  discussion: MessagesSquare,
  reminder: Bell,
  routine: CalendarClock,
  weather_alert: CloudLightning,
  media_airing: Clapperboard,
  sms: MessageSquareText,
  peers: Users,
  phone_call: PhoneCall,
  workboard: SquareKanban,
  meeting: ClipboardList,
  mcp_contract: Plug,
  incident: Siren,
};

/** The glyph of an event this build does not know. */
export const NOTIFICATION_FALLBACK_ICON: LucideIcon = Bell;

/** Whether a value the API sent is an event this build knows. */
export function isNotificationEvent(value: unknown): value is NotificationEvent {
  return typeof value === 'string' && (NOTIFICATION_EVENTS as readonly string[]).includes(value);
}

/**
 * An event's label key — and the generic one for an event this build does not know: a
 * server deployed after the page was loaded may name a newer event, and the banner stands
 * in every page's layout (its glyph is then the bell: `NOTIFICATION_FALLBACK_ICON`).
 */
export function noticeEventLabelKey(event: string): string {
  return isNotificationEvent(event)
    ? `notifications.events.${event}.label`
    : 'notices.event_fallback';
}

type OfferRule = (config: AppConfig | null | undefined, superuser: boolean) => boolean;

/**
 * Whether the instance offers the feature each event comes from, to this account.
 *
 * Reminders and routines are always wired. Interests and proactive discussions have
 * no deployment flag: the operator's switch alone answers (ADR-280), and a map that
 * names neither leaves them offered once a configuration is there. The incidents are
 * an administrator's (the API lists them to superusers only).
 */
const OFFERED: Record<NotificationEvent, OfferRule> = {
  heartbeat: config => capabilityAvailable(config, 'heartbeat'),
  interest: config => capabilityEnabled(config?.capabilities, 'interests', Boolean(config)),
  discussion: config =>
    capabilityEnabled(config?.capabilities, 'proactive_discussions', Boolean(config)),
  reminder: () => true,
  routine: () => true,
  weather_alert: config => capabilityAvailable(config, 'weather_alerts'),
  media_airing: config => mediaAvailable(config),
  sms: config => smsAvailable(config),
  peers: config => peersAvailable(config ?? null),
  phone_call: config => capabilityAvailable(config, 'telephony'),
  workboard: config => workboardAvailable(config),
  meeting: config => meetingsAvailable(config),
  mcp_contract: config => capabilityAvailable(config, 'mcp'),
  incident: (_config, superuser) => superuser,
};

/** Whether the grid offers an event's row to this account (never a row it cannot receive). */
export function notificationEventOffered(
  event: NotificationEvent,
  config: AppConfig | null | undefined,
  superuser: boolean
): boolean {
  return OFFERED[event](config, superuser);
}

/** Whether this instance offers the banner at all (`features.notification_banner_enabled`). */
export function noticeBannerOffered(config: AppConfig | null | undefined): boolean {
  return config?.features?.notification_banner_enabled === true;
}
