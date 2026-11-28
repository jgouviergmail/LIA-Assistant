/**
 * What the SMS sending surfaces read of the server's answers (spec 2026-11-18, § 5.4, § 5.7).
 *
 * Pure: the refusal a send met, as the i18n key that tells it; the state a sent SMS stands in,
 * as the person reads it (never « sent »: LIA hands an e-mail to the iPhone, it cannot know
 * the SMS left); whether a typed recipient reads as a number (the classification itself stays
 * on the server — no phone library ships to the browser); and how many SMS a text takes.
 */
import { ApiError } from '@/lib/api-client';
import { z } from '@/lib/zod';
import type { SmsLine, SmsOutgoingState } from '@/types/sms';

const codeRefusal = z.object({
  detail: z
    .object({
      error_code: z.string(),
      cap: z.number().int().optional(),
      retry_after: z.number().int().optional(),
    })
    .passthrough(),
});
const fieldRefusal = z.object({
  detail: z.object({ type: z.string(), ctx: z.record(z.string(), z.unknown()).optional() }),
});

/** Refusals the sending door names, each told by its own key (`sms.send.errors.*`). */
const CODES: Readonly<Record<string, string>> = {
  MAIL_CONNECTOR_NONE: 'mail_connector_none',
  MAIL_CONNECTOR_NO_ADDRESS: 'mail_connector_no_address',
  DESTINATION_CHANGED: 'destination_changed',
  SMS_SENDING_DISABLED: 'disabled',
  CAPABILITY_DISABLED: 'not_offered',
  SMS_SEND_DAY_CAP: 'day_cap',
  SMS_SEND_MINUTE_CAP: 'minute_cap',
  STORAGE_FULL: 'storage_full',
  SMS_SUBMISSION_REUSED: 'reused',
  SMS_NOT_RETRYABLE: 'not_retryable',
  SMS_DESTINATION_CODE_WRONG: 'destination_code_wrong',
  SMS_DESTINATION_CODE_EXPIRED: 'destination_code_expired',
  SMS_DESTINATION_CODE_TOO_SOON: 'destination_code_too_soon',
  SMS_DESTINATION_MAIL_FAILED: 'destination_mail_failed',
};
const TYPES: Readonly<Record<string, string>> = {
  sms_recipient_refused: 'recipient_refused',
  sms_recipient_duplicate: 'recipient_duplicate',
  sms_text_sensitive: 'text_sensitive',
  sms_reply_line_mismatch: 'reply_line_mismatch',
  sms_destination_invalid: 'destination_invalid',
};

export interface SmsSendRefusal {
  /** The i18n key that tells it. */
  key: string;
  /** The figures it names: the cap a cap refusal reached, the seconds a code must wait. */
  values: { cap?: number; seconds?: number };
}

const FAILED: SmsSendRefusal = { key: 'sms.send.errors.failed', values: {} };

/** The refusal a send, a retry or a setting act met, as what tells it to the person. */
export function smsSendRefusal(error: unknown): SmsSendRefusal {
  if (!(error instanceof ApiError)) return FAILED;
  if (error.status === 429) return { key: 'sms.send.errors.rate_limited', values: {} };
  const coded = codeRefusal.safeParse(error.data);
  if (coded.success && coded.data.detail.error_code in CODES) {
    const { cap, retry_after: seconds } = coded.data.detail;
    return {
      key: `sms.send.errors.${CODES[coded.data.detail.error_code]}`,
      values: {
        ...(cap === undefined ? {} : { cap }),
        ...(seconds === undefined ? {} : { seconds }),
      },
    };
  }
  const field = fieldRefusal.safeParse(error.data);
  if (field.success && field.data.detail.type in TYPES)
    return { key: `sms.send.errors.${TYPES[field.data.detail.type]}`, values: {} };
  return FAILED;
}

/** Refusals of choosing or proving the address the iPhone receives: told beside its field. */
const DESTINATION_REFUSALS: ReadonlySet<string> = new Set(
  [
    'destination_invalid',
    'destination_code_wrong',
    'destination_code_expired',
    'destination_code_too_soon',
    'destination_mail_failed',
  ].map(name => `sms.send.errors.${name}`)
);

/** Whether a refusal concerns the address the iPhone receives (not a send's own refusal). */
export function isDestinationRefusal(refusal: SmsSendRefusal): boolean {
  return DESTINATION_REFUSALS.has(refusal.key);
}

/** How a sent SMS's hand-off reads; a received one has none. */
export function smsStateKey(message: Pick<SmsLine, 'direction' | 'state'>): string | null {
  if (message.direction !== 'out' || !message.state) return null;
  return SMS_STATE_KEYS[message.state];
}

const SMS_STATE_KEYS: Readonly<Record<SmsOutgoingState, string>> = {
  queued: 'sms.state.sending',
  sending: 'sms.state.sending',
  emailed: 'sms.state.emailed',
  failed: 'sms.state.failed',
  unknown: 'sms.state.unknown',
};

/** A hand-off that certainly never left may be handed over again. */
export function smsRetryable(message: Pick<SmsLine, 'direction' | 'state'>): boolean {
  return message.direction === 'out' && message.state === 'failed';
}

/** One that may have left is sent again only as a NEW submission the person makes. */
export function smsMayHaveLeft(message: Pick<SmsLine, 'direction' | 'state'>): boolean {
  return message.direction === 'out' && message.state === 'unknown';
}

/** Digits, an optional leading +, phone punctuation: the server's own reading of a number. */
const NUMBER_QUERY = /^\+?[\d\s().\-/]+$/;
/** Digits a number needs before the server reads it as one. */
const NUMBER_QUERY_MIN_DIGITS = 3;

/** Whether what is typed is a number (the server then says what kind of line it is). */
export function readsAsNumber(text: string): boolean {
  const typed = text.trim();
  return NUMBER_QUERY.test(typed) && typed.replace(/\D/g, '').length >= NUMBER_QUERY_MIN_DIGITS;
}

/**
 * The GSM 03.38 default alphabet and its extension table: a text written only with these is
 * sent in 7-bit septets (160 per SMS, 153 per part); anything else, as UCS-2 (70, 67).
 */
const GSM_BASIC = new Set(
  '@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !"#¤%&\'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà'
);
const GSM_EXTENSION = new Set('^{}\\[~]|€\f');

export interface SmsLength {
  /** Characters as the person counts them (code points). */
  characters: number;
  /** SMS the text takes on a phone network, at the most likely encoding. */
  segments: number;
}

/** How long a text is, and how many SMS it is likely to take. */
export function smsLength(text: string): SmsLength {
  const characters = [...text].length;
  if (characters === 0) return { characters, segments: 0 };
  let septets = 0;
  let gsm = true;
  for (const character of text) {
    if (GSM_BASIC.has(character)) septets += 1;
    else if (GSM_EXTENSION.has(character)) septets += 2;
    else {
      gsm = false;
      break;
    }
  }
  if (gsm) return { characters, segments: septets <= 160 ? 1 : Math.ceil(septets / 153) };
  // UCS-2 counts UTF-16 code units: an emoji outside the basic plane takes two.
  const units = text.length;
  return { characters, segments: units <= 70 ? 1 : Math.ceil(units / 67) };
}
