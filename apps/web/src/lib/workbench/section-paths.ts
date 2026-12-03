/**
 * Where the sections of « Tools » stand, and where the reminders are opened from elsewhere.
 *
 * Apart from `sections.ts` on purpose: that module names what the rail draws (icons,
 * translation keys), and a hook mounted on every page — the handover of a proposal to its
 * form — must reach a section's address without carrying the rail's words to routes that
 * never draw them (`scoped-translations.guard.test.ts`).
 *
 * Pure: no icon, no translation key.
 */
import type { AppConfig } from '@/hooks/useAppConfig';
import type { Language } from '@/i18n/settings';
import { settingsSectionHref } from '@/lib/settings-sections';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

import { workbenchAvailable } from './availability';
import { WORKBENCH_ROOT } from './tools';

/** A section of the row that is no connector tool. */
export type WorkbenchSectionId = 'sms' | 'reminders';

/** What a section's door is read from: the app configuration, possibly not loaded. */
export type SectionConfig = AppConfig | null | undefined;

/**
 * @param id - A section.
 * @returns Its route, before localization.
 */
export function sectionPath(id: WorkbenchSectionId): string {
  return `${WORKBENCH_ROOT}/${id}`;
}

/**
 * Where the reminders are read and written by hand: their page of the Tools where the
 * instance offers the Tools, their section of the settings otherwise.
 *
 * @param lng - The reader's language.
 * @param config - The app configuration, possibly not loaded (then the settings, which every
 *   instance has).
 * @returns The localized address.
 */
export function remindersHref(lng: Language, config: SectionConfig): string {
  return workbenchAvailable(config)
    ? buildLocalizedPath(sectionPath('reminders'), lng)
    : settingsSectionHref(lng, 'reminders');
}
