'use client';

/**
 * SettingsRail — the navigation half of the master-detail settings shell.
 *
 * A `<nav>` of real buttons, one per visible section, grouped under their tab
 * and group headings. The rail is the map; the pane is the territory: the
 * active section is stated with `aria-current` — never with `disabled`, which
 * would blur a keyboard user (apps/web/CLAUDE.md).
 *
 * Tab and group labels are deliberately NOT headings: on desktop the rail is
 * visible next to the overview, whose `SettingsGroupLabel` h2s own the page
 * outline — the same labels as h2 twice would double every group in a screen
 * reader's heading navigation. Structure for assistive tech comes from the
 * landmark, the lists and each group's disclosure.
 *
 * ## The groups fold, and fold closed
 *
 * Owner request 2026-12-23. Fifty rows under twelve bands is a wall wherever
 * the rail is the whole settings list (a phone), and a long column beside the
 * pane elsewhere: the reader lands on the bands and opens the one they came
 * for. Three rules keep the fold from costing them their place:
 *
 *   - **a fold never hides « you are here ».** The group of the section shown
 *     in the pane unfolds itself when that section ARRIVES — a row, a card of
 *     the overview, a search pick, a link. On arrival only: the reader stays
 *     free to fold it back, and it stays folded until another section opens;
 *   - **the platform owns the disclosure.** A native `<details>`, as
 *     `Disclosure` is: its semantics, its keyboard and its open/closed
 *     announcement are the browser's. Fully controlled, for the reason
 *     `ui/disclosure.tsx` gives (React and the DOM must always agree);
 *   - **a folded group keeps its rows in the document**, deliberately unlike
 *     `Disclosure`, which unmounts what would otherwise fetch. These rows read
 *     nothing, and kept there an engine that reveals a closed `<details>` on a
 *     text match still reaches a section by its name and opens the group that
 *     holds it; `onToggle` then tells the rail. Played 2026-12-23: Firefox
 *     reveals the row and the chevron turns, WebKit finds the text and reveals
 *     nothing; Chromium documents the reveal for its find-in-page, which no
 *     script can drive.
 */

import { useState, type ReactNode } from 'react';

import { ChevronRight, Puzzle, Settings, Shield } from '@/lib/icons';
import type { LucideIcon } from '@/lib/icons';

import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { MonochromeIcons } from '@/lib/icon-style-context';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import { SETTINGS_GROUP_TONES, toneForSection } from '@/lib/settings-group-tones';
import type { SettingsGroupKey } from '@/lib/settings-search';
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

/**
 * The group under which the rail lists a section.
 *
 * Read from the MODEL, never from the section table: a section the rail does
 * not list (its capability closed, `/config` not answered yet) has no row to
 * show, so no group to open for it.
 *
 * @param model - What the rail draws.
 * @param token - The section shown in the pane, if any.
 * @returns The key of its group, or null while the rail does not list it.
 */
function groupListing(
  model: SettingsShellTab[],
  token: SettingsSectionToken | null
): SettingsGroupKey | null {
  if (token === null) return null;
  for (const tab of model) {
    for (const group of tab.groups) {
      if (group.sections.some(section => section.token === token)) return group.key;
    }
  }
  return null;
}

interface RailGroupProps {
  /** Already translated — the band's words, and the disclosure's name. */
  label: string;
  /** The group's tone band, a literal class of `SETTINGS_GROUP_TONES`. */
  band: string;
  open: boolean;
  /** Told of every change, the browser's own (find-in-page) included. */
  onOpenChange: (open: boolean) => void;
  children: ReactNode;
}

/** One group of the rail: its band, which folds and unfolds the rows under it. */
function RailGroup({ label, band, open, onOpenChange, children }: RailGroupProps) {
  return (
    <details open={open} onToggle={event => onOpenChange(event.currentTarget.open)}>
      {/* Full ink on the group's band, never an opacity modifier: `/75`
          measured 3.05:1 at 11 px — the exact ADR-172 trap (axe run 3).
          Hierarchy comes from size, weight and the band, never from fading
          the ink; the label over the band is measured in
          `design-contrast.guard.test.ts`. The gap under it (`mb-1`) is
          load-bearing: the tones are fixed and the current row follows the
          accent, so some group's band IS that row's colour under every accent
          — flush, the highlight lost its top edge into the band.

          The chevron is part of the label, not an icon of the page: it is
          drawn in the label's ink whatever icon style the person chose
          (`MonochromeIcons`), so the measured pair covers it too. The coloured
          families would lay their fixed blue and violet over twelve tones that
          nobody measured them against.

          It stands BEFORE the label and travels with it: below `lg` the band
          spans the page and its label is centred, so a chevron parked at the
          far edge would sit a screen away from the word it qualifies.

          The label keeps EXACTLY the room it had. The band's insets were
          0.75rem a side; the chevron (0.875rem), its gap (0.125rem) and the
          insets left (0.25rem a side) add up to the same 1.5rem, in rem, so at
          every width and every text size a label takes the lines it took
          before the chevron came. A first attempt on wider insets left the
          label 218 px of its 228 beside the pane: measured 2026-12-23 over the
          nine text fonts and the six languages, at least three labels that
          stood on one line then took two (« Automatisierung & Überwachung » in
          Merriweather, « Connections & Integrations » in Libre Baskerville).

          Below `lg` the band is the first thing a finger meets, hence the 44 px
          it shares with the rows; from `lg` up it keeps its compact height.
          The label may shrink and break like a row's title: a long word at a
          large text size wraps inside the band instead of pushing it wider
          than the screen. */}
      <summary
        className={cn(
          'flex cursor-pointer select-none list-none items-center justify-center gap-0.5',
          'text-px-11 font-semibold uppercase tracking-wide text-foreground',
          'mt-2 mb-1 min-h-11 rounded-lg px-1 py-1.5 text-center',
          'lg:min-h-0 lg:justify-start lg:text-left',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background',
          '[&::-webkit-details-marker]:hidden',
          band
        )}
      >
        <MonochromeIcons>
          <ChevronRight
            className={cn(
              'h-3.5 w-3.5 shrink-0 transition-transform motion-reduce:transition-none',
              open && 'rotate-90'
            )}
            aria-hidden="true"
          />
        </MonochromeIcons>
        <span className="min-w-0 break-words">{label}</span>
      </summary>
      {children}
    </details>
  );
}

export function SettingsRail({ lng, model, activeToken, onSelect }: SettingsRailProps) {
  const { t } = useTranslation(lng);

  const activeGroup = groupListing(model, activeToken);
  /** The groups shown unfolded. On arrival: none, but the open section's. */
  const [unfolded, setUnfolded] = useState<ReadonlySet<SettingsGroupKey>>(
    () => new Set(activeGroup ? [activeGroup] : [])
  );
  // The section whose group was last unfolded FOR the reader: the one in the
  // pane, once the rail lists it. Derived during render rather than in an
  // effect, so the row never paints folded first; compared to a remembered
  // value rather than applied on every render, so a group the reader folded
  // stays folded until ANOTHER section arrives.
  const arrival = activeGroup === null ? null : activeToken;
  const [arrived, setArrived] = useState(arrival);
  if (arrived !== arrival) {
    setArrived(arrival);
    if (activeGroup !== null && !unfolded.has(activeGroup)) {
      setUnfolded(new Set(unfolded).add(activeGroup));
    }
  }

  const setGroupOpen = (key: SettingsGroupKey, open: boolean) =>
    setUnfolded(current => {
      // The browser reports the state the rail itself just set: nothing to do.
      if (current.has(key) === open) return current;
      const next = new Set(current);
      if (open) next.add(key);
      else next.delete(key);
      return next;
    });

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
              <RailGroup
                key={group.key}
                label={t(`settings.groups.${group.key}`)}
                band={SETTINGS_GROUP_TONES[group.key].band}
                open={unfolded.has(group.key)}
                onOpenChange={open => setGroupOpen(group.key, open)}
              >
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
              </RailGroup>
            ))}
          </div>
        );
      })}
    </nav>
  );
}
