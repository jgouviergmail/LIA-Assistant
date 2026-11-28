'use client';

import { DescribedField } from '@/components/ui/described-field';
import { Languages } from '@/lib/icons';
import { NativeSelect } from '@/components/ui/native-select';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { EXCHANGE_LANGUAGES, exchangeLanguageName } from '@/lib/training-preparation';
import type { TrainingExchangeLanguage } from '@/types/training';

/**
 * The language of the EXCHANGES alone: what the simulated counterpart speaks or
 * writes. The review stays in the person's own language, which the first option
 * also keeps for the exchanges.
 */
export function TheatreExchangeLanguage({
  value,
  onChange,
  disabled,
  lng,
}: {
  value: TrainingExchangeLanguage | null;
  onChange: (next: TrainingExchangeLanguage | null) => void;
  /** A retried passage keeps the language its dialogue was held in. */
  disabled: boolean;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  return (
    <DescribedField
      icon={Languages}
      label={t('theatre.exchange_language')}
      description={t('theatre.help.exchange_language')}
    >
      {hint => (
        <NativeSelect
          aria-describedby={hint}
          id={`${hint}-control`}
          value={value ?? ''}
          disabled={disabled}
          onChange={event =>
            onChange(EXCHANGE_LANGUAGES.find(code => code === event.target.value) ?? null)
          }
        >
          <option value="">{t('theatre.exchange_language_own')}</option>
          {EXCHANGE_LANGUAGES.map(code => (
            <option key={code} value={code}>
              {exchangeLanguageName(code)}
            </option>
          ))}
        </NativeSelect>
      )}
    </DescribedField>
  );
}
