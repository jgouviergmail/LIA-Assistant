/**
 * Hook for real-time notifications via Server-Sent Events (SSE).
 *
 * Connects to the backend SSE endpoint and listens for:
 * - reminders
 * - Other notification types
 * - the thread's own sync signals (ADR-320), handed to their own callback
 *
 * A dropped stream is reopened for as long as the tab is looked at — never
 * given up on: a channel that stops after five failures leaves the chat
 * silent until a manual reload, which is the defect ADR-320 fixed. Retries
 * wait longer each time, up to a ceiling, pause while the tab is hidden and
 * start again at once when the device is back online. A reopened stream is
 * announced: Pub/Sub keeps nothing, so whatever was published meanwhile is
 * lost and the caller catches up.
 */

'use client';

import { useState, useEffect, useCallback, useRef } from 'react';
import { createStore } from 'zustand/vanilla';
import { useStore } from 'zustand';
import { useSmsNotificationSignals } from '@/hooks/useSmsNotificationSignals';
import { useNewsNotificationSignals } from '@/hooks/useNewsNotificationSignals';
import { NEWS_CHANGED } from '@/lib/news/notification';
import { LIVE_SESSION_ENDED, receiveLiveSessionEnded } from '@/lib/live/ended-elsewhere';
import { SMS_RECEIVED, type SmsReceivedSignal } from '@/lib/sms/notification';
import type { ReminderSnoozeOffer } from '@/lib/reminder-firing';
import { z } from '@/lib/zod';
import { logger } from '@/lib/logger';
import { redirectToLogin } from '@/lib/api-client';
import { readAnswer } from '@/lib/server-answer';
import { onForegroundMessage } from '@/lib/firebase';
import type { MessagePayload } from 'firebase/messaging';
import {
  COMPANION_WEATHER_SIGNAL,
  useCompanionEnvironmentStore,
} from '@/stores/companionEnvironmentStore';
import { MAIL_ANALYSIS_SIGNAL, useMailAnalysisSignalStore } from '@/stores/mailAnalysisStore';
import { NOTICES_CHANGED, useNoticeSignalStore } from '@/stores/noticeStore';

/**
 * A proactive notification's type: the dispatcher prefixes the task that sent
 * it (`proactive_interest`, `proactive_phone_call`, `proactive_meeting`…). The
 * family is open — a new task is a new member — and is routed by its prefix.
 */
export type ProactiveNotificationType = `proactive_${string}`;

export type NotificationType =
  | 'reminder'
  | 'system'
  | 'oauth_health_critical'
  | ProactiveNotificationType
  | 'scheduled_action'
  | 'admin_broadcast';

/** The thread's own sync signals (ADR-320) — never shown as notifications. */
type ConversationSignalType =
  'conversation_updated' | 'conversation_reset' | 'conversation_metadata';
export interface ConversationSignal {
  type: ConversationSignalType;
  conversation_id: string;
}

const CONVERSATION_SIGNALS: ReadonlySet<string> = new Set<ConversationSignalType>([
  'conversation_updated',
  'conversation_reset',
  'conversation_metadata',
]);

/** First reconnect delay; each further failure waits one unit more. */
export const RECONNECT_DELAY_MS = 3000;
/** The longest wait between two attempts: retries never stop, they slow down. */
export const RECONNECT_MAX_DELAY_MS = 60_000;

export interface Notification {
  id: string;
  type: NotificationType;
  content: string;
  reminder_id?: string;
  /** A reminder's recorded occurrence, which its toast may postpone (ADR-268). */
  firing_id?: string;
  /** The short delay that toast offers, in minutes. */
  snooze_short_minutes?: number;
  target_id?: string;
  action_id?: string;
  connector_id?: string;
  connector_type?: string;
  display_name?: string;
  authorize_url?: string;
  broadcast_id?: string;
  metadata?: Record<string, unknown>;
  /**
   * Whether the open app shows it as a toast: the person's choice for its event,
   * stamped by the server on the live event and the push alike (ADR-406). Absent from
   * a notification outside the grid (a broadcast, a connector's health): shown.
   */
  toast?: boolean;
  timestamp: Date;
  read: boolean;
}

export interface UseNotificationsOptions {
  /** Authenticated owner of phone resource signals. Never supplied by a payload. */
  ownerId?: string;
  onSmsReceived?: (signal: SmsReceivedSignal) => void;
  /** Enable SSE connection (default: true) */
  enableSSE?: boolean;
  /** Enable FCM foreground messages (default: true) */
  enableFCM?: boolean;
  /** Is user authenticated? SSE only connects when true */
  isAuthenticated?: boolean;
  /** Callback when notification received */
  onNotification?: (notification: Notification) => void;
  /** Callback when reminder received; `offer` when its occurrence can be postponed */
  onReminder?: (
    content: string,
    reminderId: string,
    offer?: ReminderSnoozeOffer,
    shown?: boolean
  ) => void;
  /** Callback when proactive notification received (interest, heartbeat, etc.) */
  onProactiveNotification?: (
    content: string,
    targetId: string,
    metadata?: Record<string, unknown>,
    shown?: boolean
  ) => void;
  /**
   * Callback when scheduled action execution completes. The metadata names
   * the annex a run asked there answered in (`conversation_id`), else nothing.
   */
  onScheduledAction?: (
    content: string,
    actionId: string,
    title: string,
    metadata?: Record<string, unknown>,
    shown?: boolean
  ) => void;
  /** Callback when OAuth health critical received (expired/error) */
  onOAuthCritical?: (notification: Notification) => void;
  /** The thread's sync signals (ADR-320): a message landed, or the
   *  conversation was reset. Not notifications: never listed nor counted. */
  onConversationEvent?: (signal: ConversationSignal) => void;
  /** A dropped stream is open again: what was published meanwhile is lost. */
  onReconnected?: () => void;
}

export interface UseNotificationsReturn {
  /** List of received notifications */
  notifications: Notification[];
  /** Whether SSE is connected */
  isConnected: boolean;
  /** Last error message */
  error: string | null;
  /** Clear all notifications */
  clearNotifications: () => void;
  /** Mark notification as read */
  markAsRead: (id: string) => void;
  /** Mark all as read */
  markAllAsRead: () => void;
  /** Unread count */
  unreadCount: number;
}

/**
 * Type-specific side-effect callbacks a notification can trigger. The last argument,
 * `shown`, is the person's toast choice for the notification's event (ADR-406): false
 * only when the server said so, so a notification outside the grid still shows.
 */
export interface NotificationRouteHandlers {
  onReminder?: (
    content: string,
    reminderId: string,
    offer?: ReminderSnoozeOffer,
    shown?: boolean
  ) => void;
  onProactiveNotification?: (
    content: string,
    targetId: string,
    metadata?: Record<string, unknown>,
    shown?: boolean
  ) => void;
  onScheduledAction?: (
    content: string,
    actionId: string,
    title: string,
    metadata?: Record<string, unknown>,
    shown?: boolean
  ) => void;
  onOAuthCritical?: (notification: Notification) => void;
}

type NotificationRoute = (notification: Notification, h: NotificationRouteHandlers) => void;

/** What a reminder event offers to postpone, when its occurrence was recorded. */
function reminderSnoozeOffer(n: Notification): ReminderSnoozeOffer | undefined {
  return n.firing_id && n.snooze_short_minutes
    ? { firingId: n.firing_id, shortMinutes: n.snooze_short_minutes }
    : undefined;
}

/** Exact-type routes (proactive_* is prefix-matched separately in
 * routeNotification). Each guards on the entity id it needs. */
const NOTIFICATION_ROUTES: Record<string, NotificationRoute> = {
  reminder: (n, h) => {
    if (n.reminder_id)
      h.onReminder?.(n.content, n.reminder_id, reminderSnoozeOffer(n), n.toast !== false);
  },
  scheduled_action: (n, h) => {
    if (n.action_id) {
      const title = (n.metadata?.title as string) || n.action_id;
      h.onScheduledAction?.(n.content, n.action_id, title, n.metadata, n.toast !== false);
    }
  },
  oauth_health_critical: (n, h) => h.onOAuthCritical?.(n),
};

/** Dispatch a notification to its type-specific handler (audit F011). Extracted
 * so ``addNotification`` stays a thin store-update + route call.
 * admin_broadcast is intentionally NOT routed — BroadcastProvider owns its own
 * SSE/FCM listeners. */
export function routeNotification(notification: Notification, h: NotificationRouteHandlers): void {
  // proactive_* is a family (interest, heartbeat, …) matched by prefix.
  if ((notification.type as string).startsWith('proactive_') && notification.target_id) {
    h.onProactiveNotification?.(
      notification.content,
      notification.target_id,
      notification.metadata,
      notification.toast !== false
    );
    return;
  }
  if (Object.hasOwn(NOTIFICATION_ROUTES, notification.type)) {
    NOTIFICATION_ROUTES[notification.type](notification, h);
  }
}

/**
 * The annex a pushed notification went to, as the SSE half names it: present
 * for an annex only, absent (never empty) for Main (ADR-378 amendment).
 */
function fcmDiscussion(d: Record<string, string>): { conversation_id?: string } {
  return d.conversation_id ? { conversation_id: d.conversation_id } : {};
}

/** Rebuild proactive/scheduled metadata from the flat FCM data fields. */
function buildFcmMetadata(
  fcmType: NotificationType | undefined,
  d: Record<string, string>
): Record<string, unknown> | undefined {
  if (fcmType && (fcmType as string).startsWith('proactive_')) {
    return {
      type: fcmType,
      target_id: d.target_id,
      feedback_enabled: d.feedback_enabled === 'true',
      // The push half of a card must describe the same notification as the
      // archived half. Without it, a verdict given here names no notification:
      // nothing reaches the audit trail, and — an interest card's `target_id`
      // being the INTEREST — the backend would lock every other card of that
      // interest rather than this one. Spread so an absent run_id leaves no
      // key at all: `proactiveFeedbackProps` reads it as a string and would
      // forward '' as though it identified something.
      ...(d.run_id ? { run_id: d.run_id } : {}),
      ...(d.message_id ? { message_id: d.message_id } : {}),
      ...(d.sensitive_in_app_only === 'true' ? { sensitive_in_app_only: true } : {}),
      ...fcmDiscussion(d),
    };
  }
  if (fcmType === 'scheduled_action') {
    return {
      type: 'scheduled_action',
      action_id: d.action_id,
      title: d.title,
      ...fcmDiscussion(d),
    };
  }
  return undefined;
}

/** Reconstruct a Notification from a flat FCM foreground payload (audit F011).
 * FCM sends flat ``data`` fields (not nested); the stable id resolves to the
 * first present entity id (falling back to a timestamped synthetic id). */
export function buildNotificationFromFcm(payload: MessagePayload): Notification {
  const d = (payload.data ?? {}) as Record<string, string>;
  const fcmType = d.type as NotificationType | undefined;
  return {
    id:
      d.reminder_id ||
      d.target_id ||
      d.action_id ||
      d.connector_id ||
      d.broadcast_id ||
      `fcm-${Date.now()}`,
    type: fcmType || 'system',
    content: payload.notification?.body || d.body || d.message || '',
    reminder_id: d.reminder_id,
    firing_id: d.firing_id,
    target_id: d.target_id,
    action_id: d.action_id,
    connector_id: d.connector_id,
    connector_type: d.connector_type,
    display_name: d.display_name,
    authorize_url: d.authorize_url,
    broadcast_id: d.broadcast_id,
    metadata: buildFcmMetadata(fcmType, d),
    ...(d.toast === 'false' ? { toast: false } : d.toast === 'true' ? { toast: true } : {}),
    timestamp: new Date(),
    read: false,
  };
}

/** The stream every notice arrives on, as the API client names its endpoints. */
const NOTICE_STREAM = '/notifications/stream';
const PROACTIVE_TYPE = /^proactive_[a-z0-9_]+$/;
const sseNotice = z.object({
  // The proactive family is matched by its prefix, as `routeNotification`
  // routes it: listing its members refused every task nobody had added here
  // (a call's return, a meeting's minutes, a peer's message), and the
  // notification died at this boundary with no toast.
  type: z
    .union([
      z.enum([
        'reminder',
        'system',
        'oauth_health_critical',
        'scheduled_action',
        'admin_broadcast',
      ]),
      z.custom<ProactiveNotificationType>(
        value => typeof value === 'string' && PROACTIVE_TYPE.test(value)
      ),
    ])
    .default('system'),
  content: z.string().optional(),
  message: z.string().optional(),
  reminder_id: z.string().optional(),
  firing_id: z.string().optional(),
  snooze_short_minutes: z.number().int().positive().optional(),
  target_id: z.string().optional(),
  action_id: z.string().optional(),
  connector_id: z.string().optional(),
  connector_type: z.string().optional(),
  display_name: z.string().optional(),
  authorize_url: z.string().optional(),
  broadcast_id: z.string().optional(),
  title: z.string().optional(),
  metadata: z.record(z.string(), z.unknown()).optional(),
  toast: z.boolean().optional(),
});
/**
 * Runtime DTO at the untrusted SSE boundary; no payload is written to logs.
 *
 * A notice the page cannot read is refused whole and reported as a refused answer
 * of the stream: the server published it and saw nothing go wrong.
 */
export function buildNotificationFromSse(payload: unknown): Notification {
  const data = readAnswer(sseNotice, payload, { method: 'GET', endpoint: NOTICE_STREAM });
  return {
    ...data,
    id:
      [data.reminder_id, data.target_id, data.action_id, data.connector_id, data.broadcast_id].find(
        Boolean
      ) ?? `notif-${Date.now()}`,
    content: data.content ?? data.message ?? '',
    // A routine's event carries its identity flat; its metadata names the
    // annex a run asked there answered in, and is kept beside it.
    metadata:
      data.type === 'scheduled_action'
        ? { ...data.metadata, type: data.type, action_id: data.action_id, title: data.title }
        : data.metadata,
    timestamp: new Date(),
    read: false,
  };
}

/**
 * Hook for real-time notifications.
 *
 * @example
 * ```tsx
 * const { notifications, unreadCount, isConnected } = useNotifications({
 *   onReminder: (content, reminderId) => {
 *     toast.info(content);
 *     // Optionally scroll to the reminder in conversation
 *   },
 * });
 * ```
 */
export function useNotifications(options: UseNotificationsOptions = {}): UseNotificationsReturn {
  const {
    ownerId,
    onSmsReceived,
    enableSSE = true,
    enableFCM = true,
    isAuthenticated = false,
    onNotification,
    onReminder,
    onProactiveNotification,
    onScheduledAction,
    onOAuthCritical,
    onConversationEvent,
    onReconnected,
  } = options;

  const { receiveSms, refreshSms } = useSmsNotificationSignals(ownerId, onSmsReceived);
  const { receiveNews, refreshNews } = useNewsNotificationSignals(ownerId);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  // Connection status belongs to the external transport, per hook lifetime.
  // Its store preserves immediate setup/closure without effect-driven React copies.
  const [connection] = useState(() =>
    createStore<{ isConnected: boolean; error: string | null }>(() => ({
      isConnected: false,
      error: null,
    }))
  );
  const isConnected = useStore(connection, state => state.isConnected);
  const error = useStore(connection, state => state.error);
  const setIsConnected = useCallback(
    (value: boolean) => connection.setState({ isConnected: value }),
    [connection]
  );
  const setError = useCallback(
    (value: string | null) => connection.setState({ error: value }),
    [connection]
  );

  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const reconnectAttempts = useRef(0);
  const sessionRevokedRef = useRef(false);
  const clearNotifications = useCallback(() => {
    setNotifications(previous => (previous.length ? [] : previous));
  }, []);
  const [authentication, setAuthentication] = useState(isAuthenticated);
  if (authentication !== isAuthenticated) {
    setAuthentication(isAuthenticated);
    if (!isAuthenticated) setNotifications([]);
  }
  useEffect(() => {
    if (!isAuthenticated) sessionRevokedRef.current = false;
  }, [isAuthenticated]);
  // Closed while hidden (evicted by a newer stream, or dropped): resume on
  // the next visibility rather than retry for a tab nobody looks at.
  const resumeWhenVisibleRef = useRef(false);
  // Closed by a failure or an eviction — before its first open included: the
  // next open is announced, since nothing published meanwhile reached it.
  const droppedRef = useRef(false);
  // Read through refs: a new callback identity must never rebuild the stream.
  const onConversationEventRef = useRef(onConversationEvent);
  const onReconnectedRef = useRef(onReconnected);
  useEffect(() => {
    onConversationEventRef.current = onConversationEvent;
    onReconnectedRef.current = onReconnected;
  });

  /**
   * Add a new notification to the list.
   */
  const addNotification = useCallback(
    (notification: Notification) => {
      setNotifications(prev => {
        // Avoid duplicates by checking id
        if (prev.some(n => n.id === notification.id)) {
          return prev;
        }
        return [notification, ...prev].slice(0, 50); // Keep last 50
      });

      onNotification?.(notification);

      // Type-specific side effects (admin_broadcast handled by BroadcastProvider).
      routeNotification(notification, {
        onReminder,
        onProactiveNotification,
        onScheduledAction,
        onOAuthCritical,
      });
    },
    [onNotification, onReminder, onProactiveNotification, onScheduledAction, onOAuthCritical]
  );

  /**
   * Connect to SSE endpoint.
   */
  const connectSSE = useCallback(() => {
    if (typeof window === 'undefined') return;
    if (sessionRevokedRef.current) return;
    if (eventSourceRef.current) return;

    try {
      // Build SSE URL - use direct connection to backend API
      // Cross-origin is handled by allowedDevOrigins in next.config.ts
      // Proxy doesn't work reliably with self-signed certs in Next.js 16
      const baseUrl = process.env.NEXT_PUBLIC_API_URL || '';
      const sseUrl = `${baseUrl}/api/v1${NOTICE_STREAM}`;

      const eventSource = new EventSource(sseUrl, {
        withCredentials: true,
      });

      eventSource.onopen = () => {
        if (eventSourceRef.current !== eventSource) return;
        setIsConnected(true);
        setError(null);
        reconnectAttempts.current = 0;
        if (droppedRef.current) {
          droppedRef.current = false;
          refreshSms();
          refreshNews();
          // A newer weather said while the stream was down was not heard.
          useCompanionEnvironmentStore.getState().requestRefresh();
          // Nor was a change of the inbox analysis panel, nor of the banner.
          useMailAnalysisSignalStore.getState().requestRefresh();
          useNoticeSignalStore.getState().requestRefresh();
          onReconnectedRef.current?.();
        }

        logger.info('SSE: Connected to notifications stream', {
          component: 'useNotifications',
        });
      };

      // Handler for parsing notification events
      const handleNotificationEvent = (event: MessageEvent) => {
        if (eventSourceRef.current !== eventSource) return;
        try {
          const data = JSON.parse(event.data);
          if (data.type === NEWS_CHANGED) {
            receiveNews(data);
            return;
          }
          if (data.type === SMS_RECEIVED) {
            receiveSms(data);
            return;
          }
          if (data.type === LIVE_SESSION_ENDED) {
            // A Live session's books closed: the page holding it cuts its connection.
            receiveLiveSessionEnded(data);
            return;
          }
          if (data.type === COMPANION_WEATHER_SIGNAL) {
            // LIA read newer weather at the person's place: the face reads it (ADR-294).
            useCompanionEnvironmentStore.getState().requestRefresh();
            return;
          }
          if (data.type === NOTICES_CHANGED) {
            // The banner changed (a notice queued or read elsewhere): it reads again.
            useNoticeSignalStore.getState().requestRefresh();
            return;
          }
          if (data.type === MAIL_ANALYSIS_SIGNAL) {
            // What the inbox analysis panel shows changed: an open panel reads it again.
            useMailAnalysisSignalStore.getState().requestRefresh();
            return;
          }
          if (CONVERSATION_SIGNALS.has(data.type)) {
            // The thread's own sync signal, not a notification (ADR-320).
            if (typeof data.conversation_id === 'string' && data.conversation_id) {
              onConversationEventRef.current?.({
                type: data.type as ConversationSignalType,
                conversation_id: data.conversation_id,
              });
            }
            return;
          }

          const notification = buildNotificationFromSse(data);

          addNotification(notification);

          logger.debug('SSE: Notification received', {
            component: 'useNotifications',
            type: notification.type,
          });
        } catch (error) {
          logger.warn('SSE: Failed to parse message', {
            component: 'useNotifications',
            errorType: error instanceof Error ? error.name : typeof error,
          });
        }
      };

      // Listen for custom "notification" event type (backend sends: event: notification)
      eventSource.addEventListener('notification', handleNotificationEvent);

      // Also listen for default message events (fallback)
      eventSource.onmessage = handleNotificationEvent;

      // The backend caps concurrent streams per user (newest wins) and tells
      // an evicted stream so before closing it. This is a deliberate verdict,
      // not a failure: close without burning retry attempts or surfacing an
      // error. A visible tab is in active use and retakes a slot right away;
      // a hidden tab waits until the user looks at it again.
      eventSource.addEventListener('superseded', () => {
        if (eventSourceRef.current !== eventSource) return;
        logger.info('SSE: Stream superseded by a newer one', {
          component: 'useNotifications',
        });
        eventSource.close();
        eventSourceRef.current = null;
        setIsConnected(false);
        droppedRef.current = true;
        if (document.visibilityState === 'visible') {
          connectSSE();
        } else {
          resumeWhenVisibleRef.current = true;
        }
      });

      // « Sign out this device »: the server closed the stream because the
      // session is gone (point 22). Reconnecting would only meet a 401 at
      // every backoff step — close for good and send the page to the login.
      eventSource.addEventListener('session_revoked', () => {
        if (eventSourceRef.current !== eventSource) return;
        logger.info('SSE: Session revoked', { component: 'useNotifications' });
        sessionRevokedRef.current = true;
        resumeWhenVisibleRef.current = false;
        if (reconnectTimeoutRef.current) {
          clearTimeout(reconnectTimeoutRef.current);
          reconnectTimeoutRef.current = null;
        }
        eventSource.close();
        eventSourceRef.current = null;
        setIsConnected(false);
        redirectToLogin();
      });

      eventSource.onerror = _event => {
        if (eventSourceRef.current !== eventSource) return;
        logger.warn('SSE: Connection error', {
          component: 'useNotifications',
          readyState: eventSource.readyState,
        });

        setIsConnected(false);
        eventSource.close();
        eventSourceRef.current = null;
        droppedRef.current = true;

        if (document.visibilityState === 'hidden') {
          // Nobody looks at this tab: retrying would only load the server.
          resumeWhenVisibleRef.current = true;
          return;
        }
        // Never given up on: each failure waits longer, up to a ceiling.
        reconnectAttempts.current += 1;
        const delay = Math.min(
          RECONNECT_DELAY_MS * reconnectAttempts.current,
          RECONNECT_MAX_DELAY_MS
        );
        reconnectTimeoutRef.current = setTimeout(() => {
          logger.info('SSE: Attempting reconnect', {
            component: 'useNotifications',
            attempt: reconnectAttempts.current,
          });
          connectSSE();
        }, delay);
      };

      eventSourceRef.current = eventSource;
    } catch (err) {
      logger.error('SSE: Failed to create EventSource', err as Error, {
        component: 'useNotifications',
      });
      setError('Failed to connect to notification server');
    }
  }, [addNotification, receiveSms, refreshSms, receiveNews, refreshNews, setIsConnected, setError]);

  /**
   * Disconnect SSE.
   */
  const disconnectSSE = useCallback(() => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }

    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }

    setIsConnected(false);
    reconnectAttempts.current = 0;
    resumeWhenVisibleRef.current = false;
    droppedRef.current = false;
  }, [setIsConnected]);

  // Setup SSE connection (only when authenticated)
  useEffect(() => {
    if (!enableSSE) return;
    // The previous effect's cleanup already closes a revoked transport.
    if (!isAuthenticated) return;
    connectSSE();
    return () => disconnectSSE();
  }, [enableSSE, isAuthenticated, connectSSE, disconnectSSE]);

  // Resume a stream closed while hidden when the tab returns to the
  // foreground (an evicted one then wins a slot back, by design), and reopen
  // one at once when the device is back online — no need to wait a backoff
  // delay computed while the network was down.
  useEffect(() => {
    if (!enableSSE || !isAuthenticated) return;

    const handleVisibility = () => {
      if (document.visibilityState === 'visible' && resumeWhenVisibleRef.current) {
        resumeWhenVisibleRef.current = false;
        connectSSE();
      }
    };
    const handleOnline = () => {
      if (eventSourceRef.current) return;
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
        reconnectTimeoutRef.current = null;
      }
      reconnectAttempts.current = 0;
      if (document.visibilityState === 'hidden') {
        resumeWhenVisibleRef.current = true;
        return;
      }
      connectSSE();
    };
    document.addEventListener('visibilitychange', handleVisibility);
    window.addEventListener('online', handleOnline);
    return () => {
      document.removeEventListener('visibilitychange', handleVisibility);
      window.removeEventListener('online', handleOnline);
    };
  }, [enableSSE, isAuthenticated, connectSSE]);

  // Setup FCM foreground message handler
  useEffect(() => {
    if (!enableFCM || !isAuthenticated) return;
    if (typeof window === 'undefined') return;

    let subscribed = true;
    const unsubscribe = onForegroundMessage((payload: MessagePayload) => {
      if (!subscribed || sessionRevokedRef.current) return;
      logger.info('FCM: Foreground message received', {
        component: 'useNotifications',
      });

      if (payload.data?.type === SMS_RECEIVED) {
        receiveSms(payload.data);
        return;
      }
      // FCM sends flat data (not nested) — rebuild the Notification shape.
      addNotification(buildNotificationFromFcm(payload));
    });

    return () => {
      subscribed = false;
      unsubscribe?.();
    };
  }, [enableFCM, isAuthenticated, addNotification, receiveSms]);

  /**
   * Mark a notification as read.
   */
  const markAsRead = useCallback((id: string) => {
    setNotifications(prev => prev.map(n => (n.id === id ? { ...n, read: true } : n)));
  }, []);

  /**
   * Mark all notifications as read.
   */
  const markAllAsRead = useCallback(() => {
    setNotifications(prev => prev.map(n => ({ ...n, read: true })));
  }, []);

  const unreadCount = notifications.filter(n => !n.read).length;

  return {
    notifications,
    isConnected,
    error,
    clearNotifications,
    markAsRead,
    markAllAsRead,
    unreadCount,
  };
}
