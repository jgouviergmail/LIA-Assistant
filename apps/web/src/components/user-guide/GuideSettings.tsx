'use client';

/**
 * A chapter's settings: where each one is, what it changes, what it holds today.
 *
 * The title, the icon and the path are the settings page's own; the chapter only
 * says why. What the theme needs comes first, what refines it after.
 */

import type { TFunction } from 'i18next';
import Link from 'next/link';

import type { Language } from '@/i18n/settings';
import { ChevronRight, ListChecks, Signpost, type LucideIcon } from '@/lib/icons';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import { guideSettingHref } from '@/lib/user-guide/links';
import type { GuideSettingView } from '@/lib/user-guide/view';

import { SettingState, useSettingStates, type SettingStates } from './SettingState';

interface RowsProps {
  lng: Language;
  icon: LucideIcon;
  title: string;
  settings: readonly GuideSettingView[];
  states: SettingStates;
  t: TFunction;
}

function Rows({ lng, icon: RubricIcon, title, settings, states, t }: RowsProps) {
  if (settings.length === 0) return null;
  return (
    <div className="space-y-2.5">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <RubricIcon aria-hidden="true" className="h-4 w-4 shrink-0 text-primary" />
        {title}
      </h3>
      <ul className="divide-y divide-border rounded-surface border border-border bg-card">
        {settings.map(setting => {
          const Icon = SETTINGS_SECTION_ICONS[setting.token];
          return (
            <li key={setting.token}>
              <Link
                href={guideSettingHref(lng, setting.token)}
                prefetch={false}
                className="flex items-start gap-3.5 p-4 transition-colors hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
              >
                <span className="flex shrink-0 rounded-lg bg-primary/10 p-2">
                  <Icon aria-hidden="true" className="h-4 w-4 text-primary" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="font-semibold">{setting.title}</span>
                    <SettingState token={setting.token} states={states} t={t} />
                  </span>
                  <span className="mt-1 block text-sm leading-relaxed">{setting.why}</span>
                  <span className="mt-1 block text-xs text-muted-foreground">{setting.path}</span>
                </span>
                <ChevronRight
                  aria-hidden="true"
                  className="mt-2 h-4 w-4 shrink-0 text-muted-foreground"
                />
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export interface GuideSettingsProps {
  lng: Language;
  /** The settings this instance offers, in the chapter's order. */
  settings: readonly GuideSettingView[];
  t: TFunction;
}

export function GuideSettings({ lng, settings, t }: GuideSettingsProps) {
  const states = useSettingStates();
  const shared = { lng, states, t };
  return (
    <div className="space-y-6">
      <Rows
        {...shared}
        icon={ListChecks}
        title={t('user_guide.chapter.settings_first')}
        settings={settings.filter(setting => setting.required)}
      />
      <Rows
        {...shared}
        icon={Signpost}
        title={t('user_guide.chapter.settings_refine')}
        settings={settings.filter(setting => !setting.required)}
      />
    </div>
  );
}
