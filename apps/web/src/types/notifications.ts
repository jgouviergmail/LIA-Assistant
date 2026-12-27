/**
 * Shapes of the banner's notices and of the per-event channel grid (ADR-406), as the
 * API answers them (`domains/notifications/notice_schemas.py`,
 * `preferences_schemas.py`).
 */

import type {
  NotificationChannel,
  NotificationEvent,
  NotificationGroup,
} from '@/lib/notifications/events';

/** A notice about a message LIA wrote: « open » jumps to it in its discussion. */
export interface ChatNoticeTarget {
  kind: 'chat';
  conversation_id: string;
  /** The main discussion opens without its id. */
  main: boolean;
  message_id: string;
  message_created_at: string;
}

/** A notice about a received SMS: the SMS route reads it (authority, sender's name). */
export interface SmsNoticeTarget {
  kind: 'sms';
  message_id: string;
}

export type NoticeTarget = ChatNoticeTarget | SmsNoticeTarget;

/** A reminder occurrence the banner may still postpone, by the toast's short « later ». */
export interface NoticeSnooze {
  firing_id: string;
  until: string;
  short_minutes: number;
}

/** One unread notice. */
export interface Notice {
  id: string;
  event: NotificationEvent;
  created_at: string;
  /** The message as plain text, bounded; null for an SMS. */
  preview: string | null;
  preview_truncated: boolean;
  /** A personal subject: the folded banner shows a neutral line, never the text. */
  sensitive: boolean;
  target: NoticeTarget;
  snooze?: NoticeSnooze | null;
}

/** The newest unread notices and the exact total. */
export interface NoticePage {
  items: Notice[];
  total: number;
  /** The read's instant: « mark all as read » stops there. */
  as_of: string;
}

/** One row of the grid. */
export interface EventChannels {
  event: NotificationEvent;
  group: NotificationGroup;
  push: boolean;
  toast: boolean;
  banner: boolean;
  /** As the person set it; honoured only while `email_available`. */
  email: boolean;
}

/** The whole grid. */
export interface NotificationPreferences {
  events: EventChannels[];
  /** Whether this instance offers the banner at all. */
  banner_enabled: boolean;
  /** Whether the account has an active mailbox for LIA: the e-mail column shows only then. */
  email_available: boolean;
}

/** One switch flipped. */
export interface NotificationChannelUpdate {
  event: NotificationEvent;
  channel: NotificationChannel;
  enabled: boolean;
}
