'use client';

/**
 * MediaSettings — the person's choices for the « Média » section: the country of
 * its TV guide and cinema, the view each tab opens on, the favourite channels, and
 * whether they are told when a film of their list airs.
 *
 * A RECORD (ADR-280): the section exists wherever the deployment mounts the Media
 * section, whatever the operator's switch says; switched off, the choices stay
 * readable, the controls are closed and the section says why. Every change is
 * saved at once with the field it changes, shown at once, and put back and said
 * when it fails (`useMediaPreferencesWriter`, the writer the guide's stars share);
 * a save never unmounts the form.
 */

import { SettingsSection } from '@/components/settings/SettingsSection';
import { InfoBox } from '@/components/ui/info-box';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useMediaPreferences } from '@/hooks/useMedia';
import { useTranslation } from '@/i18n/client';
import { Clapperboard } from '@/lib/icons';
import { mediaAvailable } from '@/lib/media/availability';
import type { BaseSettingsProps } from '@/types/settings';
import { useMediaPreferencesWriter } from '../use-media-preferences-writer';
import { MediaAiringAlertField } from './MediaAiringAlertField';
import { MediaGenreFields } from './MediaGenreFields';
import { MEDIA_SETTINGS_FIRST_FIELD, MediaChoiceFields } from './MediaChoiceFields';
import { MediaFavoriteFields } from './MediaFavoriteFields';

/** The keyboard back on the section's first control once its choices are read again. */
function focusFirstField() {
  document.getElementById(MEDIA_SETTINGS_FIRST_FIELD)?.focus();
}

export function MediaSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const preferences = useMediaPreferences();
  const writer = useMediaPreferencesWriter(preferences, 'media.settings.save_failed');
  // The record shows whatever the operator's switch says; its changes close with it.
  const open = mediaAvailable(config);
  const shown = writer.shown;
  return (
    <SettingsSection
      value="media"
      icon={Clapperboard}
      title={t('media.settings.title')}
      description={t('media.settings.description')}
    >
      {/* Mounted whatever the read says: it shows nothing until the choices could not be read,
          and stays mounted to hand the keyboard to the first field once its Retry worked. The
          choices on screen are never taken back for a later re-read that fails. */}
      <ReadFailure
        reads={shown ? [] : [preferences]}
        message={t('media.settings.read_failed')}
        retryLabel={t('media.tv.states.retry')}
        onRecovered={focusFirstField}
      />
      {shown ? (
        <div className="space-y-4" aria-busy={writer.saving}>
          {open ? null : (
            <InfoBox variant="warning" role="status" className="text-sm">
              {t('media.settings.switched_off')}
            </InfoBox>
          )}
          <MediaChoiceFields lng={lng} shown={shown} open={open} onChange={writer.change} />
          <MediaFavoriteFields lng={lng} shown={shown} open={open} writer={writer} />
          <MediaGenreFields lng={lng} shown={shown} open={open} onChange={writer.change} />
          <MediaAiringAlertField
            lng={lng}
            shown={shown}
            open={open}
            saving={writer.saving}
            onChange={writer.change}
          />
        </div>
      ) : preferences.error ? null : (
        <div className="space-y-4" aria-hidden="true">
          <Skeleton className="h-40 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      )}
    </SettingsSection>
  );
}
