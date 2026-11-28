'use client';

/**
 * Where the « Média » section reads, and what it opens on: the country of its TV
 * guide and its cinema (a served country, or the one the person's language names,
 * said), and the view each tab shows first.
 */

import { FormSection } from '@/components/ui/form-section';
import { NativeSelect } from '@/components/ui/native-select';
import { useTranslation } from '@/i18n/client';
import { getIntlLocale, type Language } from '@/i18n/settings';
import { Globe } from '@/lib/icons';
import { countryName } from '@/lib/media/format';
import { oneOf } from '@/lib/media/url-state';
import {
  CINEMA_VIEWS,
  TV_VIEWS,
  type MediaPreferences,
  type MediaPreferencesChange,
} from '@/types/media';

/** The select value standing for « the country my language names ». */
const FOLLOW_LANGUAGE = 'language';

/** The id of the section's first control: where the keyboard lands when the section recovers. */
export const MEDIA_SETTINGS_FIRST_FIELD = 'media-settings-country';

interface MediaChoiceFieldsProps {
  lng: Language;
  shown: MediaPreferences;
  /** Whether a change can be made (the operator's switch). */
  open: boolean;
  onChange: (change: MediaPreferencesChange) => void;
}

export function MediaChoiceFields({ lng, shown, open, onChange }: MediaChoiceFieldsProps) {
  const { t } = useTranslation(lng);
  const follows = shown.country_chosen === null;
  const countries = [...shown.countries].sort((a, b) =>
    countryName(a.code, lng).localeCompare(countryName(b.code, lng), getIntlLocale(lng))
  );
  return (
    <FormSection icon={Globe} title={t('media.settings.place_title')} surface="nested">
      <div className="space-y-4">
        <NativeSelect
          id={MEDIA_SETTINGS_FIRST_FIELD}
          label={t('media.settings.country')}
          value={follows ? FOLLOW_LANGUAGE : (shown.country_chosen ?? FOLLOW_LANGUAGE)}
          disabled={!open}
          onChange={event =>
            onChange({
              country: event.target.value === FOLLOW_LANGUAGE ? null : event.target.value,
            })
          }
        >
          <option value={FOLLOW_LANGUAGE}>
            {follows
              ? t('media.settings.country_follow_now', { country: countryName(shown.country, lng) })
              : t('media.settings.country_follow')}
          </option>
          {countries.map(country => (
            <option key={country.code} value={country.code}>
              {countryName(country.code, lng)}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect
          label={t('media.settings.tv_view')}
          value={shown.tv_view}
          disabled={!open}
          onChange={event => {
            const view = oneOf(TV_VIEWS, event.target.value);
            if (view) onChange({ tv_view: view });
          }}
        >
          {TV_VIEWS.map(view => (
            <option key={view} value={view}>
              {t(`media.tv.views.${view}`)}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect
          label={t('media.settings.cinema_view')}
          value={shown.cinema_view}
          disabled={!open}
          onChange={event => {
            const view = oneOf(CINEMA_VIEWS, event.target.value);
            if (view) onChange({ cinema_view: view });
          }}
        >
          {CINEMA_VIEWS.map(view => (
            <option key={view} value={view}>
              {t(`media.cinema.views.${view}`)}
            </option>
          ))}
        </NativeSelect>
      </div>
    </FormSection>
  );
}
