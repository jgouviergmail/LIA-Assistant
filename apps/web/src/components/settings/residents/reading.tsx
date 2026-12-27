/**
 * What the pieces of the « Autonomous accounts » section share: the words they read, the
 * reader's language and zone, and how an instant and an account are written.
 */
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate } from '@/lib/format';
import type { ResidentAdminRow } from '@/types/residents';

export const RESIDENTS_KEYS = 'settings.admin.residents';

/**
 * How often the section reads its clock again, in milliseconds: « in 5 minutes » moves with it,
 * and what lies less than one step ahead may already have come.
 */
export const CLOCK_STEP_MS = 30_000;

/** An instant as an administrator reads it: day and time, in their zone. */
const DATE_TIME: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: 'short' };

export interface ResidentReading {
  t: TextTranslator;
  lng: Language;
  readerZone: string;
}

export function instantText(at: string, { lng, readerZone }: ResidentReading): string {
  return formatDate(at, lng, { ...DATE_TIME, timeZone: readerZone });
}

export function Instant({ at, reading }: { at: string; reading: ResidentReading }) {
  return <time dateTime={at}>{instantText(at, reading)}</time>;
}

/** The name an account goes by here: its holder's, or its address when it has none. */
export function residentName({ full_name: name, email }: ResidentAdminRow): string {
  return name || email;
}
