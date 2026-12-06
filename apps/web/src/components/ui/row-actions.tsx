'use client';

/**
 * RowActions — the ONE way a list row exposes its actions (owner arbitration
 * 2026-08-05, layout program).
 *
 * Before this component the three category screens had three patterns:
 * hover-revealed buttons (invisible to a keyboard user, whose focus lands on
 * `opacity-0` controls), a tap-anywhere card handler gated on
 * `window.innerWidth`, and a full-screen mobile Dialog duplicated per screen.
 * ADR-207's lesson generalises: an affordance the pointer must reveal is not
 * an affordance.
 *
 * - From `sm` up: one ghost icon button per action, ALWAYS visible, the
 *   destructive one carrying its red at rest (the passkeys pattern).
 * - Below `sm`: a single "⋮" trigger opening a lightweight DropdownMenu —
 *   one tap fewer than the old Dialog, and the same component everywhere.
 * - A `pinned` action stays an icon beside the "⋮" where the others fold, and
 *   is never repeated in its menu: ONE node at every width, so the focus it
 *   holds survives a resize (a mail's delete, owner request 2026-11-27).
 *
 * Strings come translated from the caller (ADR-206: a primitive never invents
 * a user-facing string); `menuLabel` must NAME THE ROW ("Actions — Standup"),
 * because on a list every anonymous "⋮" reads the same to a screen reader.
 */

import Link from 'next/link';

import type { LucideIcon } from '@/lib/icons';
import { MoreVertical } from '@/lib/icons';

import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { cn } from '@/lib/utils';

export interface RowAction {
  /** Stable identity of the action within the row. */
  key: string;
  /** Already translated; the name of its icon, which stands among the other rows' icons. */
  label: string;
  /**
   * Its word in the « ⋮ » menu, where `menuLabel` has named the row already: a list of acts that
   * repeat a subject on every line reads as a list of subjects. Left out, the label.
   */
  menuText?: string;
  icon: LucideIcon;
  onSelect: () => void;
  /** `destructive` carries red at rest — never revealed by hover only. */
  tone?: 'default' | 'destructive';
  disabled?: boolean;
  /** Replaces the icon with a spinner and disables the control. */
  loading?: boolean;
  /**
   * Refused for a reason the caller explains on activation (a cap reached):
   * stated with `aria-disabled`, still focusable, still fires — `disabled`
   * would hide the reason with the click.
   */
  blocked?: boolean;
  /** Extra classes for the `sm+` icon button (e.g. a pinned state tint). */
  iconClassName?: string;
  /**
   * A navigation rather than a handler (a file download): both renderings
   * become real links the browser handles, `onSelect` is then unused.
   */
  href?: string;
  /**
   * A page of the application the act opens (the mail behind a row): both
   * renderings become Next links that keep the scroll, `onSelect` is then unused.
   */
  to?: string;
  /** Stays an icon beside the « ⋮ » when the others fold, and never enters its menu. */
  pinned?: boolean;
}

export interface RowActionsProps {
  actions: RowAction[];
  /**
   * Accessible name of the phone "⋮" trigger. Must identify the row, not just
   * say "actions": a list renders one trigger per row.
   */
  menuLabel: string;
  /**
   * Force the « ⋮ » menu at every width.
   *
   * The breakpoint below asks the VIEWPORT how much room there is, which is
   * the right question for a full-width row and the wrong one for a row inside
   * a narrow container. A workboard card lives in a ~208 px column whatever
   * the screen: three inline icon buttons took half of it and landed on the
   * text beside them.
   */
  compact?: boolean;
  /**
   * The « ⋮ » below `sm`, and nothing from `sm` up: a row whose acts stand in a detail one press
   * away there (a task, owner request 2026-12-05). No icon is drawn that no width shows.
   */
  phoneOnly?: boolean;
  className?: string;
}

/**
 * One action as an icon button: a handler, a download or a page of the application. Exported for
 * a row that sets one act apart from its « ⋮ » (a phone's mail row keeps its delete at its lower
 * corner, owner request 2026-12-05).
 */
export function RowActionIcon({
  action,
  className: place,
}: {
  action: RowAction;
  className?: string;
}) {
  const Icon = action.icon;
  const glyph = action.loading ? (
    <LoadingSpinner size="default" aria-hidden="true" />
  ) : (
    <Icon className="h-4 w-4" aria-hidden="true" />
  );
  const className = cn(
    action.tone === 'destructive' && 'text-destructive hover:text-destructive',
    action.iconClassName,
    place
  );
  if (action.href || action.to) {
    return (
      <Button variant="ghost" size="icon" asChild className={className}>
        {action.to ? (
          <Link href={action.to} scroll={false} aria-label={action.label} title={action.label}>
            {glyph}
          </Link>
        ) : (
          <a href={action.href} download aria-label={action.label} title={action.label}>
            {glyph}
          </a>
        )}
      </Button>
    );
  }
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-label={action.label}
      title={action.label}
      disabled={action.disabled}
      aria-busy={action.loading || undefined}
      aria-disabled={action.loading || action.blocked || undefined}
      onClick={() => {
        if (!action.loading) action.onSelect();
      }}
      className={className}
    >
      {glyph}
    </Button>
  );
}

/**
 * Compact rides a line of badges rather than a row of its own: a 36 px control beside 20 px
 * pills reads as misaligned whatever the flex alignment says.
 */
const COMPACT_SQUARE = 'h-7 w-7';

export function RowActions({
  actions,
  menuLabel,
  compact,
  phoneOnly,
  className,
}: RowActionsProps) {
  const pinned = actions.filter(action => action.pinned);
  const folded = actions.filter(action => !action.pinned);
  return (
    <div className={cn('flex shrink-0 items-center gap-1', phoneOnly && 'sm:hidden', className)}>
      {/* sm+: every action one tap away, none hidden behind a hover. */}
      {!phoneOnly && (
        <div className={cn('hidden gap-1', !compact && 'sm:flex')}>
          {folded.map(action => (
            <RowActionIcon key={action.key} action={action} />
          ))}
        </div>
      )}
      {/* Drawn once, at every width: last of the row from sm, beside the ⋮ below. */}
      {pinned.map(action => (
        <RowActionIcon key={action.key} action={action} className={cn(compact && COMPACT_SQUARE)} />
      ))}

      {/* Phone: one ⋮ → a menu, not a full-screen dialog. */}
      {folded.length > 0 && (
        <FoldedActions actions={folded} menuLabel={menuLabel} compact={compact} />
      )}
    </div>
  );
}

/**
 * The « ⋮ » and its menu: below `sm`, or at every width where the row is compact. While one of
 * its acts is on its way, the « ⋮ » says so, as the icon of the act does where they are laid out:
 * the menu closed on the press, and nothing else would.
 */
function FoldedActions({
  actions,
  menuLabel,
  compact,
}: Pick<RowActionsProps, 'actions' | 'menuLabel' | 'compact'>) {
  const busy = actions.some(action => action.loading);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className={cn(compact ? COMPACT_SQUARE : 'sm:hidden')}
          aria-label={menuLabel}
          aria-busy={busy || undefined}
        >
          {busy ? (
            <LoadingSpinner size="default" aria-hidden="true" />
          ) : (
            <MoreVertical className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {actions.map(action => {
          const Icon = action.icon;
          const content = (
            <>
              {action.loading ? (
                // Decorative: the item is named by its visible label.
                <LoadingSpinner size="default" aria-hidden="true" />
              ) : (
                <Icon aria-hidden="true" />
              )}
              {action.menuText ?? action.label}
            </>
          );
          const className = cn(
            action.tone === 'destructive' && 'text-destructive focus:text-destructive'
          );
          if (action.to) {
            return (
              <DropdownMenuItem key={action.key} asChild className={className}>
                <Link href={action.to} scroll={false}>
                  {content}
                </Link>
              </DropdownMenuItem>
            );
          }
          if (action.href) {
            return (
              <DropdownMenuItem key={action.key} asChild className={className}>
                <a href={action.href} download>
                  {content}
                </a>
              </DropdownMenuItem>
            );
          }
          return (
            <DropdownMenuItem
              key={action.key}
              disabled={action.disabled || action.loading}
              // Radix writes `aria-disabled` for a disabled item, then spreads our props over
              // it: saying only `blocked` here erased it for an item disabled or on its way.
              aria-disabled={action.blocked || action.disabled || action.loading || undefined}
              onSelect={action.onSelect}
              className={className}
            >
              {content}
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
