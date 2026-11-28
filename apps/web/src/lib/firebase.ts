/**
 * Firebase Cloud Messaging (FCM) configuration.
 *
 * Provides push notification support for:
 * - Web browsers (Chrome, Firefox, Safari 16.4+)
 * - Mobile PWA (when installed to home screen)
 *
 * Prerequisites:
 * - Firebase project configured
 * - VAPID key generated
 * - Service worker registered
 */

import { initializeApp, getApps, getApp, FirebaseApp } from 'firebase/app';
import {
  getMessaging,
  getToken,
  onMessage,
  isSupported,
  Messaging,
  MessagePayload,
} from 'firebase/messaging';

// Firebase configuration from environment variables
const firebaseConfig = {
  apiKey: process.env.NEXT_PUBLIC_FIREBASE_API_KEY,
  authDomain: process.env.NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN,
  projectId: process.env.NEXT_PUBLIC_FIREBASE_PROJECT_ID,
  storageBucket: process.env.NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET,
  messagingSenderId: process.env.NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID,
  appId: process.env.NEXT_PUBLIC_FIREBASE_APP_ID,
};

// VAPID key for web push
const VAPID_KEY = process.env.NEXT_PUBLIC_FIREBASE_VAPID_KEY;

// Firebase app singleton
let app: FirebaseApp | null = null;
let messaging: Messaging | null = null;
let messagingInit: Promise<Messaging | null> | null = null;

function errorType(error: unknown): string {
  return error instanceof Error ? error.name : typeof error;
}

function configStatus(value: string | undefined): string {
  return value ? 'SET' : 'MISSING';
}

/**
 * Check if Firebase is properly configured.
 */
export function isFirebaseConfigured(): boolean {
  return !!(
    firebaseConfig.apiKey &&
    firebaseConfig.projectId &&
    firebaseConfig.messagingSenderId &&
    VAPID_KEY
  );
}

/**
 * Check if notifications are supported in the current browser.
 */
export function areNotificationsSupported(): boolean {
  if (typeof window === 'undefined') return false;
  return 'Notification' in window && 'serviceWorker' in navigator;
}

/**
 * Check if running as installed PWA on iOS.
 */
export function isIOSPWA(): boolean {
  if (typeof window === 'undefined') return false;
  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const isStandalone =
    (window.navigator as unknown as { standalone?: boolean }).standalone === true;
  return isIOS && isStandalone;
}

/**
 * Initialize Firebase app.
 */
function getFirebaseApp(): FirebaseApp | null {
  if (typeof window === 'undefined') return null;

  if (!isFirebaseConfigured()) {
    console.warn('[Firebase] Not configured - missing environment variables');
    return null;
  }

  if (app) return app;

  try {
    app = getApps().length > 0 ? getApp() : initializeApp(firebaseConfig);
    return app;
  } catch (error) {
    console.error('[Firebase] Initialization failed:', errorType(error));
    return null;
  }
}

/**
 * Get Firebase Messaging instance.
 */
async function getFirebaseMessaging(): Promise<Messaging | null> {
  if (typeof window === 'undefined' || !areNotificationsSupported() || !isFirebaseConfigured())
    return null;
  if (messaging) return messaging;
  if (messagingInit) return messagingInit;

  messagingInit = (async () => {
    try {
      if (!(await isSupported())) return null;
      const firebaseApp = getFirebaseApp();
      if (!firebaseApp) return null;
      messaging = getMessaging(firebaseApp);
      return messaging;
    } catch (error) {
      console.error('[Firebase] Messaging initialization failed:', errorType(error));
      return null;
    } finally {
      messagingInit = null;
    }
  })();
  return messagingInit;
}

/**
 * Request notification permission and get FCM token.
 *
 * IMPORTANT: This function MUST be called from a user interaction (click event)
 * to work properly on all browsers, especially iOS Safari.
 *
 * @returns FCM token if permission granted, null otherwise
 * @throws Error with detailed message for debugging
 */
export async function requestNotificationPermission(): Promise<string | null> {
  console.log('[Firebase] Starting permission request...');
  console.log('[Firebase] Config check:', {
    apiKey: configStatus(firebaseConfig.apiKey),
    projectId: configStatus(firebaseConfig.projectId),
    messagingSenderId: configStatus(firebaseConfig.messagingSenderId),
    vapidKey: configStatus(VAPID_KEY),
  });

  if (!areNotificationsSupported()) {
    const msg = '[Firebase] Notifications not supported in this browser';
    console.warn(msg);
    throw new Error(msg);
  }

  if (!isFirebaseConfigured()) {
    const msg = `[Firebase] Not configured - missing: ${[
      !firebaseConfig.apiKey && 'apiKey',
      !firebaseConfig.projectId && 'projectId',
      !firebaseConfig.messagingSenderId && 'messagingSenderId',
      !VAPID_KEY && 'vapidKey',
    ]
      .filter(Boolean)
      .join(', ')}`;
    console.warn(msg);
    throw new Error(msg);
  }

  try {
    // Request permission
    console.log('[Firebase] Requesting notification permission...');
    const permission = await Notification.requestPermission();
    console.log('[Firebase] Permission result:', permission);

    if (permission !== 'granted') {
      console.info('[Firebase] Notification permission denied');
      return null;
    }

    // Get messaging instance
    console.log('[Firebase] Getting messaging instance...');
    const messagingInstance = await getFirebaseMessaging();
    if (!messagingInstance) {
      throw new Error('[Firebase] Messaging instance not available');
    }

    // Register service worker
    console.log('[Firebase] Registering service worker...');
    const registration = await navigator.serviceWorker.register('/firebase-messaging-sw.js', {
      scope: '/',
    });
    console.log('[Firebase] Service worker registered:', registration.scope);

    // Wait for service worker to be ready
    console.log('[Firebase] Waiting for service worker to be ready...');
    await navigator.serviceWorker.ready;
    console.log('[Firebase] Service worker is ready');

    // Get FCM token
    console.log('[Firebase] Getting FCM token with VAPID key...');
    const token = await getToken(messagingInstance, {
      vapidKey: VAPID_KEY,
      serviceWorkerRegistration: registration,
    });

    if (token) {
      console.info('[Firebase] FCM token obtained');
      return token;
    } else {
      throw new Error('[Firebase] No FCM token received from Firebase');
    }
  } catch (error) {
    console.error('[Firebase] Error getting FCM token:', errorType(error));
    throw error;
  }
}

/**
 * Return this device's existing FCM token, WITHOUT ever prompting.
 *
 * SEC-039 — logging out has to revoke this device's push registration, and the
 * revocation is keyed on the token value. `requestNotificationPermission()`
 * cannot serve that purpose: it calls `Notification.requestPermission()`, which
 * would pop a permission dialog at the exact moment someone is signing out.
 *
 * Returns null, never throws, whenever the answer would be "nothing to revoke":
 * unsupported browser, unconfigured Firebase, permission not granted, or no
 * service-worker registration. A logout must complete regardless — failing to
 * revoke is a degradation, refusing to sign out is an outage.
 *
 * @returns The current FCM token, or null when there is none to revoke.
 */
export async function getExistingFcmToken(): Promise<string | null> {
  try {
    if (!areNotificationsSupported() || !isFirebaseConfigured()) return null;
    if (Notification.permission !== 'granted') return null;

    const messagingInstance = await getFirebaseMessaging();
    if (!messagingInstance) return null;

    // Reuse the existing registration rather than registering one: at logout we
    // are tearing down, not setting up.
    const registration = await navigator.serviceWorker.getRegistration('/');
    if (!registration) return null;

    return await getToken(messagingInstance, {
      vapidKey: VAPID_KEY,
      serviceWorkerRegistration: registration,
    });
  } catch {
    // Best effort by design — see the docstring.
    return null;
  }
}

/**
 * Get current notification permission status.
 */
export function getNotificationPermission(): NotificationPermission | 'unsupported' {
  if (!areNotificationsSupported()) {
    return 'unsupported';
  }
  return Notification.permission;
}

/**
 * Subscribe to foreground messages.
 *
 * These are messages received when the app is in the foreground (tab visible).
 * Background messages are handled by the service worker.
 *
 * @param callback Function to call when a message is received
 * @returns Unsubscribe function
 */
export function onForegroundMessage(
  callback: (payload: MessagePayload) => void
): (() => void) | null {
  if (typeof window === 'undefined' || !areNotificationsSupported() || !isFirebaseConfigured())
    return null;
  let cancelled = false;
  let unsubscribe: (() => void) | null = null;
  void getFirebaseMessaging()
    .then(instance => {
      if (cancelled || !instance) return;
      unsubscribe = onMessage(instance, payload => {
        if (cancelled) return;
        console.info('[Firebase] Foreground message received');
        callback(payload);
      });
    })
    .catch(error => {
      console.error('[Firebase] Foreground subscription failed:', errorType(error));
    });
  return () => {
    if (cancelled) return;
    cancelled = true;
    unsubscribe?.();
    unsubscribe = null;
  };
}

/**
 * Get device type for FCM token registration.
 */
export function getDeviceType(): 'android' | 'ios' | 'web' {
  if (typeof window === 'undefined') return 'web';

  const userAgent = navigator.userAgent.toLowerCase();

  if (/android/.test(userAgent)) {
    return 'android';
  }

  if (/iphone|ipad|ipod/.test(userAgent)) {
    return 'ios';
  }

  return 'web';
}

export { firebaseConfig, VAPID_KEY };
