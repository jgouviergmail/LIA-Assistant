/**
 * Which events the grid offers (ADR-406): never a row the person could not receive.
 */
import { describe, expect, it } from 'vitest';

import type { AppConfig } from '@/hooks/useAppConfig';
import {
  NOTIFICATION_EVENTS,
  isNotificationEvent,
  noticeEventLabelKey,
  notificationEventOffered,
} from '@/lib/notifications/events';

function config(capabilities: AppConfig['capabilities'] = {}): AppConfig {
  return {
    sse: { heartbeat_interval_seconds: 30 },
    rate_limits: { enabled: false, per_minute: 60, burst: 10 },
    i18n: { supported_languages: ['en', 'fr'], default_language: 'fr' },
    features: {
      tool_approval_enabled: false,
      attachments_enabled: true,
      rag_spaces_enabled: false,
      rag_spaces_embedding_model: 'none',
      journals_enabled: false,
    },
    capabilities,
    api_version: 'v1',
  };
}

describe('notificationEventOffered', () => {
  it('offers interests and proactive discussions while the operator says nothing', () => {
    expect(notificationEventOffered('interest', config(), false)).toBe(true);
    expect(notificationEventOffered('discussion', config(), false)).toBe(true);
  });

  it('withdraws them once the operator switched their capability off', () => {
    const off = config({
      interests: { enabled: false, family: 'proactivity' },
      proactive_discussions: { enabled: false, family: 'proactivity' },
    });

    expect(notificationEventOffered('interest', off, false)).toBe(false);
    expect(notificationEventOffered('discussion', off, false)).toBe(false);
  });

  it('always offers reminders and routines, and the incidents to an administrator only', () => {
    expect(notificationEventOffered('reminder', null, false)).toBe(true);
    expect(notificationEventOffered('routine', null, false)).toBe(true);
    expect(notificationEventOffered('incident', config(), false)).toBe(false);
    expect(notificationEventOffered('incident', config(), true)).toBe(true);
  });
});

describe('the MCP contract row', () => {
  it('is offered wherever personal MCP servers are', () => {
    expect(notificationEventOffered('mcp_contract', config(), false)).toBe(true);
  });

  it('is withdrawn when the operator switched MCP off or did not mount it', () => {
    const switchedOff = config({ mcp: { enabled: false, family: 'integrations' } });
    const unmounted = { ...config(), features: { ...config().features, mcp_user_enabled: false } };

    expect(notificationEventOffered('mcp_contract', switchedOff, false)).toBe(false);
    expect(notificationEventOffered('mcp_contract', unmounted, false)).toBe(false);
  });
});

describe('isNotificationEvent', () => {
  it('knows every event and nothing else', () => {
    for (const event of NOTIFICATION_EVENTS) expect(isNotificationEvent(event)).toBe(true);
    expect(isNotificationEvent('subagent_result')).toBe(false);
    expect(isNotificationEvent(undefined)).toBe(false);
  });
});

describe('an event this build does not know (a server deployed after the page loaded)', () => {
  it('is named generically, never by a key nobody translated', () => {
    expect(noticeEventLabelKey('media_airing')).toBe('notifications.events.media_airing.label');
    expect(noticeEventLabelKey('future_event')).toBe('notices.event_fallback');
  });
});
