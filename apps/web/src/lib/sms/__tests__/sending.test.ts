/**
 * What the SMS sending surfaces read of the server's answers (spec 2026-11-18, § 5.4, § 5.7):
 * a refusal told by its own key with the figures it names, the state a sent SMS stands in
 * (never « sent »), what may be retried or only sent again, whether a typed recipient reads as
 * a number, and how many SMS a text takes.
 */
import { describe, expect, it } from 'vitest';
import { ApiError } from '@/lib/api-client';
import {
  isDestinationRefusal,
  readsAsNumber,
  smsLength,
  smsMayHaveLeft,
  smsRetryable,
  smsSendRefusal,
  smsStateKey,
} from '../sending';

const coded = (status: number, detail: Record<string, unknown>) =>
  new ApiError('refused', status, { detail });

describe('smsSendRefusal', () => {
  it.each([
    ['MAIL_CONNECTOR_NONE', 'sms.send.errors.mail_connector_none'],
    ['MAIL_CONNECTOR_NO_ADDRESS', 'sms.send.errors.mail_connector_no_address'],
    ['DESTINATION_CHANGED', 'sms.send.errors.destination_changed'],
    ['SMS_SENDING_DISABLED', 'sms.send.errors.disabled'],
    ['CAPABILITY_DISABLED', 'sms.send.errors.not_offered'],
    ['SMS_SEND_MINUTE_CAP', 'sms.send.errors.minute_cap'],
    ['STORAGE_FULL', 'sms.send.errors.storage_full'],
    ['SMS_SUBMISSION_REUSED', 'sms.send.errors.reused'],
    ['SMS_NOT_RETRYABLE', 'sms.send.errors.not_retryable'],
    ['SMS_DESTINATION_CODE_WRONG', 'sms.send.errors.destination_code_wrong'],
    ['SMS_DESTINATION_CODE_EXPIRED', 'sms.send.errors.destination_code_expired'],
    ['SMS_DESTINATION_MAIL_FAILED', 'sms.send.errors.destination_mail_failed'],
  ])('tells %s by its own key', (code, key) => {
    expect(smsSendRefusal(coded(409, { error_code: code }))).toEqual({ key, values: {} });
  });

  it('carries the figures a refusal names: the cap reached, the seconds to wait', () => {
    expect(smsSendRefusal(coded(409, { error_code: 'SMS_SEND_DAY_CAP', cap: 50 }))).toEqual({
      key: 'sms.send.errors.day_cap',
      values: { cap: 50 },
    });
    expect(
      smsSendRefusal(coded(409, { error_code: 'SMS_DESTINATION_CODE_TOO_SOON', retry_after: 42 }))
    ).toEqual({ key: 'sms.send.errors.destination_code_too_soon', values: { seconds: 42 } });
  });

  it.each([
    ['sms_recipient_refused', 'sms.send.errors.recipient_refused'],
    ['sms_recipient_duplicate', 'sms.send.errors.recipient_duplicate'],
    ['sms_text_sensitive', 'sms.send.errors.text_sensitive'],
    ['sms_reply_line_mismatch', 'sms.send.errors.reply_line_mismatch'],
    ['sms_destination_invalid', 'sms.send.errors.destination_invalid'],
  ])('tells the field refusal %s by its own key', (type, key) => {
    expect(smsSendRefusal(coded(422, { type, loc: ['body'], msg: 'x', ctx: {} }))).toEqual({
      key,
      values: {},
    });
  });

  it('says « too many » for a window refusal and « failed » for anything it cannot read', () => {
    expect(smsSendRefusal(new ApiError('slow down', 429))).toEqual({
      key: 'sms.send.errors.rate_limited',
      values: {},
    });
    for (const unread of [
      new Error('offline'),
      'nothing',
      coded(409, { error_code: 'SOMETHING_NEW' }),
      // The private route class answers every malformed body this way, quoting nothing.
      coded(422, { error_code: 'INVALID_INPUT' }),
      new ApiError('down', 503),
    ]) {
      expect(smsSendRefusal(unread)).toEqual({ key: 'sms.send.errors.failed', values: {} });
    }
  });
});

describe('isDestinationRefusal', () => {
  it('names the refusals of choosing or proving the address the iPhone receives, and no other', () => {
    for (const code of [
      'SMS_DESTINATION_CODE_WRONG',
      'SMS_DESTINATION_CODE_EXPIRED',
      'SMS_DESTINATION_CODE_TOO_SOON',
      'SMS_DESTINATION_MAIL_FAILED',
    ]) {
      expect(isDestinationRefusal(smsSendRefusal(coded(409, { error_code: code })))).toBe(true);
    }
    expect(
      isDestinationRefusal(smsSendRefusal(coded(422, { type: 'sms_destination_invalid' })))
    ).toBe(true);
    // A send paused by a changed route is the sending's own refusal, told at the head.
    for (const code of ['DESTINATION_CHANGED', 'MAIL_CONNECTOR_NONE', 'SMS_SEND_DAY_CAP']) {
      expect(isDestinationRefusal(smsSendRefusal(coded(409, { error_code: code })))).toBe(false);
    }
    expect(isDestinationRefusal(smsSendRefusal(new Error('offline')))).toBe(false);
  });
});

describe('the state of a sent SMS', () => {
  it('reads a hand-off as what LIA knows, and a received SMS as having none', () => {
    expect(smsStateKey({ direction: 'in', state: null })).toBeNull();
    expect(smsStateKey({ direction: 'out', state: null })).toBeNull();
    expect(smsStateKey({ direction: 'out', state: 'queued' })).toBe('sms.state.sending');
    expect(smsStateKey({ direction: 'out', state: 'sending' })).toBe('sms.state.sending');
    expect(smsStateKey({ direction: 'out', state: 'emailed' })).toBe('sms.state.emailed');
    expect(smsStateKey({ direction: 'out', state: 'failed' })).toBe('sms.state.failed');
    expect(smsStateKey({ direction: 'out', state: 'unknown' })).toBe('sms.state.unknown');
  });

  it('retries only what certainly never left, and never resends what may have', () => {
    expect(smsRetryable({ direction: 'out', state: 'failed' })).toBe(true);
    expect(smsMayHaveLeft({ direction: 'out', state: 'failed' })).toBe(false);
    expect(smsRetryable({ direction: 'out', state: 'unknown' })).toBe(false);
    expect(smsMayHaveLeft({ direction: 'out', state: 'unknown' })).toBe(true);
    for (const state of ['queued', 'sending', 'emailed'] as const) {
      expect(smsRetryable({ direction: 'out', state })).toBe(false);
      expect(smsMayHaveLeft({ direction: 'out', state })).toBe(false);
    }
    expect(smsRetryable({ direction: 'in', state: null })).toBe(false);
  });
});

describe('readsAsNumber', () => {
  it.each(['+33 6 12 34 56 78', '06.12.34.56.78', '(0)6 12', '+1-212-555-0100', ' 0612 '])(
    'reads %s as a number',
    typed => expect(readsAsNumber(typed)).toBe(true)
  );
  it.each(['Alice', '06 Alice', '12', '+', '', '   ', '06#12#34'])(
    'leaves %s to the names',
    typed => expect(readsAsNumber(typed)).toBe(false)
  );
});

describe('smsLength', () => {
  it('counts nothing for no text', () => {
    expect(smsLength('')).toEqual({ characters: 0, segments: 0 });
  });

  it('fits 160 GSM characters in one SMS, then 153 per part', () => {
    expect(smsLength('a'.repeat(160))).toEqual({ characters: 160, segments: 1 });
    expect(smsLength('a'.repeat(161))).toEqual({ characters: 161, segments: 2 });
    expect(smsLength('a'.repeat(306))).toEqual({ characters: 306, segments: 2 });
    expect(smsLength('a'.repeat(307))).toEqual({ characters: 307, segments: 3 });
  });

  it('counts an extension character twice, and keeps accented GSM letters in GSM', () => {
    expect(smsLength(`${'a'.repeat(159)}€`)).toEqual({ characters: 160, segments: 2 });
    expect(smsLength('é'.repeat(160))).toEqual({ characters: 160, segments: 1 });
  });

  it('falls back to UCS-2 for anything else: 70 per SMS, 67 per part, two units per emoji', () => {
    expect(smsLength(`${'a'.repeat(69)}ç`)).toEqual({ characters: 70, segments: 1 });
    expect(smsLength(`${'a'.repeat(70)}ç`)).toEqual({ characters: 71, segments: 2 });
    expect(smsLength('😀'.repeat(35))).toEqual({ characters: 35, segments: 1 });
    expect(smsLength('😀'.repeat(36))).toEqual({ characters: 36, segments: 2 });
  });
});
