import type { SmsLine } from '@/types/sms';
import { projectLocalDays } from '@/lib/timeline-days';
export interface SmsDay {
  key: string;
  title: string;
  day: string;
  month: string;
  messages: SmsLine[];
}
/** Bounded page projection uses the account zone rather than the device clock. */
export function projectSmsDays(
  messages: readonly SmsLine[],
  locale: string,
  timeZone: string
): SmsDay[] {
  return projectLocalDays(
    messages,
    locale,
    timeZone,
    item => item.received_at,
    item => item.id
  ).map(({ items, ...day }) => ({ ...day, messages: items }));
}
