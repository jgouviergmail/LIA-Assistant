'use client';

import { ChevronDown, type LucideIcon } from '@/lib/icons';
import { useState, type ReactNode, type Ref } from 'react';

import { cn } from '@/lib/utils';

/**
 * A folded sub-block inside a settings section.
 *
 * The proactivity panel stacks a frequency form, eleven source switches and a
 * ten-row history. Shown at once that is a wall, and the reader came to change
 * one thing. Each block folds, and folds CLOSED: the section becomes an index
 * you open rather than a page you scroll past — the same reasoning as the 360°
 * relationship card, where the count on the toggle is what you choose from
 * while everything is shut.
 *
 * **Native `<details>`, not a div with a handler.** The disclosure semantics,
 * the keyboard behaviour and the open/closed announcement come from the
 * platform. `UsageStatistics` and the public FAQ already do this; a bespoke
 * toggle would owe all three by hand and get one of them wrong.
 *
 * **Closed means unmounted by default.** A `<details>` keeps its
 * content in the DOM, so a hook inside it would still run and still fetch. The
 * children render only while open, which is what lets a collapsed history cost
 * nothing. An active workflow may retain its draft and in-flight state with
 * `keepMounted` while the browser hides the closed details.
 */
export interface DisclosureProps {
  icon?: LucideIcon;
  /** Already translated — this shell never resolves a key itself. */
  title: string;
  /** Usually the exact total; rendered inside the summary, next to the title. */
  badge?: ReactNode;
  /**
   * Palette of the badge pill, as theme-token classes.
   *
   * Defaults to the neutral muted pill. A caller passes this when the count
   * itself carries meaning — "this section holds something" reads at a glance
   * when it is tinted and its empty neighbour is not. Classes rather than a
   * nested `<Badge>`: this component already IS the pill, and wrapping one in
   * the other nested two backgrounds (measured 2026-08-04).
   */
  badgeClassName?: string;
  /**
   * What the badge says in words, already translated, when a figure alone would not
   * (two figures side by side). The pill then SHOWS the figure and SAYS the phrase: a
   * screen reader hears it, a pointer reads it in the tooltip, the figure is silent.
   */
  badgeLabel?: string;
  /**
   * A second figure, in a pill of its own just BEFORE the badge — a part of the
   * total it stands beside (the day's entries before a section's count). Side by
   * side, never nested: each pill draws its own background.
   */
  leadingBadge?: ReactNode;
  /** Palette of the leading pill, as theme-token classes; the neutral pill otherwise. */
  leadingBadgeClassName?: string;
  /** The leading pill's phrase, as `badgeLabel` is the badge's. */
  leadingBadgeLabel?: string;
  /**
   * One line under the title, visible WHILE FOLDED.
   *
   * A folded block is an index entry: what it holds has to be readable before
   * opening it, or the reader opens each one to find out — which is exactly
   * the scanning the fold exists to spare them. Outside the `<summary>` it
   * would be unmounted with the children and only appear once open, i.e. once
   * it is no longer needed.
   */
  description?: string;
  /**
   * Richer content under the title row, visible WHILE FOLDED — a line of
   * status badges, typically.
   *
   * `description` is one plain line; an index entry sometimes needs to show
   * states (a call's status, outcome and relay verdict) as the same badges the
   * rest of the application uses. Rendered inside the `<summary>`, so it must
   * hold no interactive control: the whole summary is the toggle.
   */
  meta?: ReactNode;
  /**
   * Extra classes for the title icon — e.g. `animate-spin` when the icon is a
   * spinner standing for work still in progress. The theme colour stays.
   */
  iconClassName?: string;
  /** Allow long section names to wrap on narrow surfaces. */
  titleClassName?: string;
  /** Return focus when an action removes its entry from this section. */
  summaryRef?: Ref<HTMLElement>;
  /** Open on arrival. Default false, deliberately. */
  defaultOpen?: boolean;
  /** Controlled state when an action outside the disclosure must open its results. */
  open?: boolean;
  /** Alternate neutral surface when this block sits inside a primary panel. */
  surface?: 'primary' | 'nested';
  /** Notified on every state change, so a caller can enable its query. */
  onOpenChange?: (open: boolean) => void;
  className?: string;
  /** Hide the summary at a breakpoint where a controlled disclosure is always open. */
  summaryClassName?: string;
  /** Preserve a live workflow and its local draft if a person folds it temporarily. */
  keepMounted?: boolean;
  children: ReactNode;
}

const PILL = 'shrink-0 rounded-full text-xs font-medium tabular-nums';
const PILL_INSET = 'px-2 py-0.5';

/**
 * One figure of the summary, in the house pill.
 *
 * Labelled, the figure is drawn and the phrase is said: the drawn part carries the
 * inset, so it fills the pill and its tooltip answers anywhere on it, while the
 * phrase stays off screen. Unlabelled, it is the one span every caller had.
 */
function SummaryPill({
  className,
  label,
  children,
}: {
  className?: string;
  label?: string;
  children: ReactNode;
}) {
  const palette = className ?? 'bg-muted text-muted-foreground';
  if (label === undefined) {
    return <span className={cn(PILL, PILL_INSET, palette)}>{children}</span>;
  }
  return (
    <span className={cn(PILL, palette)}>
      <span aria-hidden="true" title={label} className={cn('block', PILL_INSET)}>
        {children}
      </span>
      <span className="sr-only">{label}</span>
    </span>
  );
}

/** Whether a slot was given — never its truthiness: a count of zero is shown. */
function shown(node: ReactNode): boolean {
  return node !== undefined && node !== null;
}

export function Disclosure({
  icon: Icon,
  title,
  badge,
  badgeClassName,
  badgeLabel,
  leadingBadge,
  leadingBadgeClassName,
  leadingBadgeLabel,
  description,
  meta,
  iconClassName,
  titleClassName,
  summaryRef,
  defaultOpen = false,
  open: controlledOpen,
  surface = 'primary',
  onOpenChange,
  className,
  summaryClassName,
  keepMounted,
  children,
}: DisclosureProps) {
  const [localOpen, setOpen] = useState(defaultOpen);
  const open = controlledOpen ?? localOpen;

  return (
    <details
      className={cn(
        'group rounded-lg border border-border px-3',
        surface === 'nested'
          ? 'bg-background [--lia-field-background:var(--color-card)]'
          : 'bg-card [--lia-field-background:var(--color-background)]',
        className
      )}
      // Fully controlled: React and the DOM always agree. Passing the
      // CONSTANT `defaultOpen` here would work only by accident — React skips
      // an unchanged prop, so the element the user opened keeps its attribute
      // while the vdom still believes it shut. One day a re-render disagrees
      // and the block closes under the reader's finger.
      open={open}
      onToggle={event => {
        const element = event.currentTarget as HTMLDetailsElement;
        const next = element.open;
        if (controlledOpen !== undefined) {
          if (next === controlledOpen) return;
          // Controlled: the browser already toggled the element. It shows the owner's state
          // until the owner decides (it may ask first, or refuse); its answer re-renders.
          element.open = controlledOpen;
          onOpenChange?.(next);
          return;
        }
        setOpen(next);
        onOpenChange?.(next);
      }}
    >
      {/* `list-none` removes the native marker; the chevron replaces it and
          rotates with THIS block's own state. `group-open:` matched any open
          ancestor `group`, so a folded disclosure nested in an open one showed
          an open chevron. The summary is the toggle, so the focus ring
          belongs here. */}
      <summary
        ref={summaryRef}
        className={cn(
          'flex cursor-pointer list-none items-center gap-2 py-2.5 text-sm font-medium',
          'text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          'rounded-lg',
          summaryClassName
        )}
      >
        {Icon && (
          <Icon className={cn('h-4 w-4 shrink-0 text-primary', iconClassName)} aria-hidden="true" />
        )}
        <span className="min-w-0 flex-1">
          <span className={cn('block truncate', titleClassName)}>{title}</span>
          {description && (
            <span className="block text-xs font-normal text-muted-foreground">{description}</span>
          )}
          {shown(meta) && <span className="mt-1.5 block font-normal">{meta}</span>}
        </span>
        {shown(leadingBadge) && (
          <SummaryPill className={leadingBadgeClassName} label={leadingBadgeLabel}>
            {leadingBadge}
          </SummaryPill>
        )}
        {shown(badge) && (
          <SummaryPill className={badgeClassName} label={badgeLabel}>
            {badge}
          </SummaryPill>
        )}
        <ChevronDown
          className={cn(
            'h-4 w-4 shrink-0 text-muted-foreground transition-transform motion-reduce:transition-none',
            open && 'rotate-180'
          )}
          aria-hidden="true"
        />
      </summary>
      {(open || keepMounted) && <div className="pb-3">{children}</div>}
    </details>
  );
}
