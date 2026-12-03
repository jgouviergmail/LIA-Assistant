'use client';

/**
 * The reminders, as a section of the settings.
 *
 * The screen itself is `RemindersBoard` (`components/reminders`): what is coming, and the
 * reader's hand on it. This file only gives it the settings' frame; the same board stands in
 * « Tools », right after the tasks (`components/workbench/reminders/RemindersTool`).
 */

import { useTranslation } from 'react-i18next';

import { RemindersBoard } from '@/components/reminders/RemindersBoard';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { type Language } from '@/i18n/settings';
import { Bell } from '@/lib/icons';

interface RemindersSettingsProps {
  lng: Language;
}

export function RemindersSettings({ lng }: RemindersSettingsProps) {
  const { t } = useTranslation(lng);
  return (
    <SettingsSection
      value="reminders"
      title={t('reminders.settings.title')}
      description={t('reminders.settings.description')}
      icon={Bell}
    >
      <RemindersBoard lng={lng} />
    </SettingsSection>
  );
}

export default RemindersSettings;
