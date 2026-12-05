import { useContext } from 'react';
import { useTranslation } from 'react-i18next';
import { AuthContext } from '@/lib/auth';
import { accountTimezone } from '@/lib/account-timezone';
import { formatDate } from '@/lib/format';
import { languageOf } from '@/i18n/settings';

/** Observations keep their UTC instant; every visible timestamp names the account's zone. */
export function useObservationDate() {
  const { i18n } = useTranslation();
  const timeZone = accountTimezone(useContext(AuthContext)?.user);
  return (value: string, compact = false) =>
    formatDate(value, languageOf(i18n.language), {
      ...(compact ? {} : { year: 'numeric', month: '2-digit', day: '2-digit' }),
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      timeZone,
      timeZoneName: 'short',
    });
}
