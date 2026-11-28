/**
 * The SMS sending fold's status (spec 2026-11-18, § 5.2) for hermetic journeys.
 *
 * Every screen that mounts SMS reads it — the SMS page's « New SMS », a thread's answer,
 * Settings › SMS. `smsSendingOff` serves it offered but not set up, so a screen shows the way to
 * set sending up and nothing it would refuse; a journey that sends builds its own status.
 */
import type { SmsSendingStatus } from '../../src/types/sms';
import type { MockRoute } from './api-mock';

export function smsSendingStatus(overrides: Partial<SmsSendingStatus> = {}): SmsSendingStatus {
  return {
    offered: true,
    enabled: false,
    assistant_reads: true,
    connector: 'ready',
    provider: 'microsoft',
    address: 'jeanne@outlook.example',
    destination: 'jeanne@outlook.example',
    destination_custom: false,
    destination_pending: null,
    destination_pending_until: null,
    destination_code_length: 6,
    destination_changed: false,
    has_code: false,
    sent_today: 0,
    failed_today: 0,
    uncertain_today: 0,
    region: 'FR',
    max_recipients: 10,
    max_body_chars: 1000,
    recipient_query_min_chars: 2,
    ...overrides,
  };
}

export const smsSendingOff: MockRoute = {
  url: '**/api/v1/sms/sending',
  json: smsSendingStatus(),
};
