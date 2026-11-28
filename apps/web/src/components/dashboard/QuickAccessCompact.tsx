'use client';

import { useContext } from 'react';
import { DashboardLink as Link, useDashboardNavigation } from './DashboardNavigation';
import {
  ChevronRight,
  ClipboardList,
  HelpCircle,
  LayoutGrid,
  Settings,
  Sparkles,
} from '@/lib/icons';
import type { LucideIcon } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { HeadingRule } from '@/components/ui/heading-rule';
import { worldAvailable } from '@/features/world/availability';
import { AppConfigSeedContext } from '@/hooks/useAppConfig';
import { DESTINATION_ICONS } from '@/lib/dashboard-nav-icons';
import { cn } from '@/lib/utils';

/**
 * Quick access to Help, the constellation, LIA's world, the registers and
 * Settings — a compact bar above the briefing.
 *
 * These are SECONDARY destinations sitting right before the day's content. As
 * large cards they would cost the briefing its vertical space; one bar says the
 * same thing compactly, with nothing removed.
 *
 * Relations used to sit here because it had no nav slot. It has one now
 * (`lib/dashboard-nav.ts`), so the tile was a second door to the same room —
 * removed 2026-09-04. A destination reachable from the header does not also
 * need a tile: two doors make the bar longer without making anything more
 * reachable.
 *
 * 2026-11-20 (owner): « Le monde de LIA » takes the workboard's tile, which the
 * header has carried since 2026-11-11. The world is a header destination too:
 * the owner wants it one gesture from the home page, the one exception to the
 * rule above, asked for by name. The world's tile is drawn where the
 * header draws the world — the layout's read of the configuration, the
 * operator's switch included — and never in the world's own dashboard, where
 * the reader already stands.
 *
 * Container width determines the columns: a modal can be narrower than its
 * desktop viewport. Rows remain full width on a phone, then two columns,
 * then one per tile only when the actual bar has room for labels and
 * departure icons.
 *
 * Links, not buttons: these are navigations. `<Link>` gives middle-click,
 * open-in-new-tab, the URL on hover and the "link" role — matching the rest of
 * the dashboard (`BriefingSetupHint`, the briefing cards).
 */
export interface QuickAccessCompactProps {
  /** Current URL locale segment. */
  lng: string;
}

/** One column per tile on a wide bar. Whole literals: Tailwind only generates what it reads. */
const WIDE_COLUMNS = {
  4: '@[70rem]:grid-cols-4',
  5: '@[70rem]:grid-cols-5',
} as const;

export function QuickAccessCompact({ lng }: QuickAccessCompactProps) {
  const { t } = useTranslation();
  const config = useContext(AppConfigSeedContext);
  // The embedded dashboard is the world's (`DashboardNavigationProvider`).
  const insideWorld = useDashboardNavigation() !== undefined;
  const showWorld = worldAvailable(config) && !insideWorld;

  return (
    <nav aria-labelledby="dashboard-shortcuts-heading" className="@container space-y-3">
      <h2
        id="dashboard-shortcuts-heading"
        className="flex items-center gap-2 text-base sm:text-lg font-semibold tracking-tight text-foreground"
      >
        <LayoutGrid className="h-5 w-5 text-primary shrink-0" aria-hidden="true" />
        {t('dashboard.quick_access_compact.title')}
        {/* The rubrique hairline every screen draws (owner request 2026-10-21). */}
        <HeadingRule />
      </h2>
      <div
        className={cn(
          'grid grid-cols-1 overflow-hidden rounded-surface border bg-card shadow-sm @[36rem]:grid-cols-2',
          WIDE_COLUMNS[showWorld ? 5 : 4]
        )}
      >
        <QuickAccessAction
          href={`/${lng}/dashboard/faq`}
          icon={HelpCircle}
          label={t('dashboard.quick_access_compact.help')}
          sublabel={t('dashboard.quick_access_compact.help_sub')}
          tone="primary"
        />
        {/* The constellation earns a door here rather than a sixth nav slot:
          the header row is already at its widest (six destinations, icons only
          below `xl`), and this is a place you visit, not a place you live. */}
        <QuickAccessAction
          href={`/${lng}/dashboard/capabilities`}
          icon={Sparkles}
          label={t('dashboard.quick_access_compact.capabilities')}
          sublabel={t('dashboard.quick_access_compact.capabilities_sub')}
          tone="primary"
        />
        {/* LIA's world, with the header's own name and glyph for it. */}
        {showWorld && (
          <QuickAccessAction
            href={`/${lng}/dashboard/world`}
            icon={DESTINATION_ICONS.world}
            label={t('navigation.world')}
            sublabel={t('dashboard.quick_access_compact.world_sub')}
            tone="primary"
          />
        )}
        {/* ADR-263: the register of what LIA actually did. It earns a door here
          for the same reason the constellation does — a place you visit to
          check something, not a place you live. */}
        <QuickAccessAction
          href={`/${lng}/dashboard/actions`}
          icon={ClipboardList}
          label={t('dashboard.quick_access_compact.actions')}
          sublabel={t('dashboard.quick_access_compact.actions_sub')}
          tone="success"
        />
        <QuickAccessAction
          href={`/${lng}/dashboard/settings`}
          icon={Settings}
          label={t('dashboard.quick_access_compact.settings')}
          sublabel={t('dashboard.quick_access_compact.settings_sub')}
          tone="warning"
        />
      </div>
    </nav>
  );
}

/** Per-tone classes. Kept as whole literals so Tailwind can see them. */
const TONE_CLASSES = {
  primary: { badge: 'bg-primary/10 text-primary', hover: 'hover:bg-primary/5' },
  success: { badge: 'bg-success/10 text-success', hover: 'hover:bg-success/5' },
  warning: { badge: 'bg-warning/10 text-warning', hover: 'hover:bg-warning/5' },
} as const;

interface QuickAccessActionProps {
  href: string;
  icon: LucideIcon;
  label: string;
  sublabel: string;
  tone: keyof typeof TONE_CLASSES;
}

function QuickAccessAction({ href, icon: Icon, label, sublabel, tone }: QuickAccessActionProps) {
  const toneClasses = TONE_CLASSES[tone];

  return (
    <Link
      href={href}
      className={cn(
        'group flex min-w-0 min-h-14 items-center gap-3 border-border px-4 py-3 transition-colors',
        // `ring-inset`: the bar clips its children, so an offset ring would be
        // cut off on the segment that touches the border.
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset',
        toneClasses.hover
      )}
    >
      <span
        className={cn(
          'flex h-8 w-8 shrink-0 items-center justify-center rounded-lg',
          toneClasses.badge
        )}
      >
        <Icon className="h-4 w-4" aria-hidden="true" />
      </span>
      {/* `min-w-0` is load-bearing: without it the flex item refuses to shrink
          below its intrinsic text width and the chevron is pushed out. */}
      <span className="min-w-0 flex-1">
        <span className="block break-words text-sm font-semibold text-foreground">{label}</span>
        <span className="block break-words text-xs text-muted-foreground">{sublabel}</span>
      </span>
      <ChevronRight
        className={cn(
          'h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-200',
          'motion-safe:group-hover:translate-x-0.5'
        )}
        aria-hidden="true"
      />
    </Link>
  );
}
