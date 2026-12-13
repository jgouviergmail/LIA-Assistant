'use client';

/**
 * SettingsRail — the navigation half of the master-detail settings shell.
 *
 * A `<nav>` of real buttons, one per visible section, grouped under their tab
 * and group headings. The rail is the map; the pane is the territory: every
 * section is one activation away at all times, and the active one is stated
 * with `aria-current` — never with `disabled`, which would blur a keyboard
 * user (apps/web/CLAUDE.md).
 *
 * Tab and group labels are deliberately NOT headings: on desktop the rail is
 * visible next to the overview, whose `SettingsGroupLabel` h2s own the page
 * outline — the same labels as h2 twice would double every group in a screen
 * reader's heading navigation. Structure for assistive tech comes from the
 * landmark and the lists.
 */

import { Puzzle, Settings, Shield } from '@/lib/icons';
import type { LucideIcon } from '@/lib/icons';

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import { SETTINGS_GROUP_TONES, toneForSection } from '@/lib/settings-group-tones';
import type { SettingsSectionToken, SettingsTab } from '@/lib/settings-sections';
import type { SettingsShellTab } from '@/lib/settings-shell-model';
import { cn } from '@/lib/utils';

/** Same icons the tab bar always used for the three tabs. */
const TAB_ICONS: Record<SettingsTab, LucideIcon> = {
  preferences: Settings,
  features: Puzzle,
  administration: Shield,
};

export interface SettingsRailProps {
  lng: Language;
  /** Output of `buildSettingsShellModel` for this user. */
  model: SettingsShellTab[];
  /** Section currently shown in the pane; null when the overview is shown. */
  activeToken: SettingsSectionToken | null;
  onSelect: (token: SettingsSectionToken) => void;
}

export function SettingsRail({ lng, model, activeToken, onSelect }: SettingsRailProps) {
  const { t } = useTranslation(lng);

  return (
    <nav aria-label={t('settings.shell.nav_label')} className="space-y-5">
      {model.map(tab => {
        const TabIcon = TAB_ICONS[tab.tab];
        return (
          <div
            key={tab.tab}
            className={cn(tab.tab === 'administration' && 'border-t border-border pt-5')}
          >
            {/* The two heading levels stand on BANDS at every width (owner
                request 2026-12-11, superseding the desktop half of the
                2026-08-18 arbitration: the compact grey micro-labels were
                barely visible beside the pane and barely told apart). Low
                opacity keeps them from shouting: the tab on the accent's 15%
                tint (the guarded "primary on primary/15" pair, a step above
                the current row's 10%), each group on its own tone at 10%,
                the tone its rows' icons wear. Labels stay centred below `lg`,
                where the rail IS the page (2026-08-18), and align with the
                rows from `lg` up. */}
            <p
              className={cn(
                'flex items-center gap-2 text-xs font-bold uppercase tracking-wider',
                'justify-center rounded-lg bg-primary/15 px-3 py-2 text-primary',
                'lg:justify-start'
              )}
            >
              <TabIcon className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              {t(`settings.tabs.${tab.tab}`)}
            </p>
            {tab.groups.map(group => (
              <div key={group.key}>
                {/* Full ink on the group's band, never an opacity modifier:
                    `/75` measured 3.05:1 at 11 px — the exact ADR-172 trap
                    (axe run 3). Hierarchy comes from size, weight and the
                    band, never from fading the ink; the label over the band
                    is measured in `design-contrast.guard.test.ts`. The gap
                    under it (`mb-1`) is load-bearing: the tones are fixed and
                    the current row follows the accent, so some group's band
                    IS that row's colour under every accent — flush, the
                    highlight lost its top edge into the band. */}
                <p
                  className={cn(
                    'text-px-11 font-semibold uppercase tracking-wide text-foreground',
                    'mt-2 mb-1 rounded-lg px-3 py-1.5 text-center lg:text-left',
                    SETTINGS_GROUP_TONES[group.key].band
                  )}
                >
                  {t(`settings.groups.${group.key}`)}
                </p>
                <ul className="space-y-0.5">
                  {group.sections.map(section => {
                    const Icon = SETTINGS_SECTION_ICONS[section.token];
                    const active = section.token === activeToken;
                    const tone = toneForSection(section.token);
                    return (
                      <li key={section.token}>
                        <button
                          type="button"
                          aria-current={active ? 'true' : undefined}
                          onClick={() => onSelect(section.token)}
                          className={cn(
                            'flex min-h-11 lg:min-h-0 w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-sm transition-colors',
                            'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background',
                            active
                              ? 'bg-primary/10 font-medium text-primary'
                              : 'text-foreground hover:bg-accent/60'
                          )}
                        >
                          {/* The tone marks the GROUP; the current row is
                              still unmistakable without it — the whole row
                              takes `bg-primary/10`, medium weight and the
                              accent ink, so "you are here" never rests on a
                              hue among twelve. Below `lg` this rail IS the
                              settings list, which is why it is toned at all.
                              Both grounds it sits on (page background, and
                              `accent/60` while hovered) are measured in
                              `design-contrast.guard.test.ts`. */}
                          <Icon
                            className={cn('h-4 w-4 shrink-0', active ? 'text-primary' : tone.glyph)}
                            aria-hidden="true"
                          />
                          <span className="min-w-0 flex-1 break-words">{t(section.titleKey)}</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
          </div>
        );
      })}
    </nav>
  );
}
