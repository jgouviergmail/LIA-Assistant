'use client';

/**
 * MediaSettings — the person's choices for the « Média » section, by family: what every
 * tab reads (the country, and the credits of the section's sources), then each tab's own —
 * TV (opening view, genres, favourite channels, alerts and reminders), Cinema (opening
 * view, genres), Stream (its platforms and choices).
 *
 * A RECORD (ADR-280): the section exists wherever the deployment mounts the Media
 * section, whatever the operator's switch says; switched off, the choices stay
 * readable, the controls are closed and the section says why. Every change is
 * saved at once with the field it changes, shown at once, and put back and said
 * when it fails (`useMediaPreferencesWriter`, the writer the guide's stars share);
 * a save never unmounts the form.
 */

import type { ReactNode } from 'react';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { HeadingRule } from '@/components/ui/heading-rule';
import { InfoBox } from '@/components/ui/info-box';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useMediaPreferences } from '@/hooks/useMedia';
import { useTranslation } from '@/i18n/client';
import { CalendarClock, Clapperboard, Globe, Ticket, Video, type LucideIcon } from '@/lib/icons';
import { mediaAvailable } from '@/lib/media/availability';
import type { BaseSettingsProps } from '@/types/settings';
import { useMediaPreferencesWriter } from '../use-media-preferences-writer';
import { MediaAiringAlertField } from './MediaAiringAlertField';
import { MediaCredits } from './MediaCredits';
import { MediaCinemaFields, MediaTvFields } from './MediaGenreFields';
import { MEDIA_SETTINGS_FIRST_FIELD, MediaCountryField } from './MediaChoiceFields';
import { MediaFavoriteFields } from './MediaFavoriteFields';
import { MediaStreamFields } from './MediaStreamFields';

/** The keyboard back on the section's first control once its choices are read again. */
function focusFirstField() {
  document.getElementById(MEDIA_SETTINGS_FIRST_FIELD)?.focus();
}

/**
 * One family of choices under its name: what the whole section reads, or one tab's own
 * (owner, 2026-12-02). The name is the tab's, with the tab's icon: a person looks for a
 * choice where they met what it changes.
 */
function SettingsGroup({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  /** The family's name, already translated. */
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="space-y-3" aria-label={title}>
      <div className="flex items-center gap-2 pt-1">
        <Icon className="size-5 shrink-0 text-primary" aria-hidden="true" />
        <h3 className="text-lg font-semibold">{title}</h3>
        <HeadingRule />
      </div>
      {children}
    </section>
  );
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
          {/* What every tab reads first, then each tab's own choices under its own name. */}
          <SettingsGroup icon={Globe} title={t('media.settings.groups.general')}>
            <MediaCountryField lng={lng} shown={shown} open={open} onChange={writer.change} />
            <MediaCredits lng={lng} />
          </SettingsGroup>
          <SettingsGroup icon={CalendarClock} title={t('media.tabs.tv')}>
            <MediaTvFields lng={lng} shown={shown} open={open} onChange={writer.change} />
            <MediaFavoriteFields lng={lng} shown={shown} open={open} writer={writer} />
            <MediaAiringAlertField
              lng={lng}
              shown={shown}
              open={open}
              saving={writer.saving}
              onChange={writer.change}
            />
          </SettingsGroup>
          <SettingsGroup icon={Ticket} title={t('media.tabs.cinema')}>
            <MediaCinemaFields lng={lng} shown={shown} open={open} onChange={writer.change} />
          </SettingsGroup>
          <SettingsGroup icon={Video} title={t('media.tabs.stream')}>
            <MediaStreamFields lng={lng} shown={shown} open={open} onChange={writer.change} />
          </SettingsGroup>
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
