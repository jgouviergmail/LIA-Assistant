'use client';

/**
 * Where the « Média » section reads, and what each of its tabs opens on.
 *
 * The country is the section's one transverse choice: the TV guide, the cinema and Stream
 * all read it (a served country, or the one the person's language names, said). The view a
 * tab shows first belongs to that tab: it is drawn with the tab's own choices.
 */

import { FormSection } from '@/components/ui/form-section';
import { NativeSelect } from '@/components/ui/native-select';
import { useTranslation } from '@/i18n/client';
import { getIntlLocale, type Language } from '@/i18n/settings';
import { Globe } from '@/lib/icons';
import { countryName } from '@/lib/media/format';
import { oneOf } from '@/lib/media/url-state';
import type { MediaPreferences, MediaPreferencesChange } from '@/types/media';

/** The select value standing for « the country my language names ». */
const FOLLOW_LANGUAGE = 'language';

/** The id of the section's first control: where the keyboard lands when the section recovers. */
export const MEDIA_SETTINGS_FIRST_FIELD = 'media-settings-country';

interface MediaCountryFieldProps {
  lng: Language;
  shown: MediaPreferences;
  /** Whether a change can be made (the operator's switch). */
  open: boolean;
  onChange: (change: MediaPreferencesChange) => void;
}

export function MediaCountryField({ lng, shown, open, onChange }: MediaCountryFieldProps) {
  const { t } = useTranslation(lng);
  const follows = shown.country_chosen === null;
  const countries = [...shown.countries].sort((a, b) =>
    countryName(a.code, lng).localeCompare(countryName(b.code, lng), getIntlLocale(lng))
  );
  return (
    <FormSection icon={Globe} title={t('media.settings.place_title')} surface="nested">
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
    </FormSection>
  );
}

/** The view a tab shows first: one list, the tab's own views in its own words. */
export function MediaOpeningView<View extends string>({
  label,
  views,
  value,
  open,
  name,
  onChoose,
}: {
  /** The field's name, already translated. */
  label: string;
  /** The tab's views, in the order the tab offers them. */
  views: readonly View[];
  value: View;
  /** Whether a change can be made (the operator's switch). */
  open: boolean;
  /** A view's name, already translated. */
  name: (view: View) => string;
  onChoose: (view: View) => void;
}) {
  return (
    <NativeSelect
      label={label}
      value={value}
      disabled={!open}
      onChange={event => {
        const view = oneOf(views, event.target.value);
        if (view) onChoose(view);
      }}
    >
      {views.map(view => (
        <option key={view} value={view}>
          {name(view)}
        </option>
      ))}
    </NativeSelect>
  );
}
