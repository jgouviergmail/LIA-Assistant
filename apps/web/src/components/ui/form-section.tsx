/**
 * A named group of fields, carrying the theme icon its title owes.
 *
 * The pattern it replaces is written 68 times across this application by hand
 * — `<Icon className="h-4 w-4 text-primary" />` beside a heading — with no
 * shared component. This is that component; it does not migrate the other
 * sites, it gives them somewhere to converge.
 *
 * `fieldset`/`legend` rather than a styled `div`: it makes the fields inside
 * an announced GROUP, which is what a form asking two different questions
 * ("what to do", "when") needs to stop reading as one undifferentiated column
 * of inputs. No border on the fieldset, so the legend flows as a normal block
 * instead of sitting on a rule.
 *
 * `surface="nested"` sets the group in a panel of its own, a level below the
 * card it stands in: the page's ground, its fields back on the card's (grounds
 * alternate at every level, owner rule 2026-11-08). The panel wraps the
 * fieldset, which keeps its legend in the flow.
 *
 * It resolves no string of its own: it has no domain, therefore no vocabulary
 * — the caller passes an already-translated title, the way `Skeleton` takes
 * its label (`apps/web/CLAUDE.md`).
 */

import type { LucideIcon } from '@/lib/icons';
import { cn } from '@/lib/utils';
import type { ReactNode } from 'react';

export interface FormSectionProps {
  /** The group's icon. Decorative: it repeats the title. */
  icon: LucideIcon;
  /** The group's name, already translated by the caller. */
  title: string;
  /** The fields. */
  children: ReactNode;
  /** Extra classes for the group's own spacing. */
  className?: string;
  /** `nested`: a panel of its own inside a card (the page's ground). */
  surface?: 'nested';
}

export function FormSection({ icon: Icon, title, children, className, surface }: FormSectionProps) {
  // A panel's title heads its fields: a step above their labels, ruled off them.
  const legend =
    surface === 'nested'
      ? 'mb-4 flex w-full items-center gap-2 border-b pb-3 text-base font-semibold text-foreground'
      : 'mb-3 flex items-center gap-2 text-sm font-medium text-foreground';
  // `min-w-0`: a fieldset is sized by its widest unbreakable content by default
  // (`min-inline-size: min-content`), so one long address inside it pushed the whole group,
  // its buttons included, past its card on a phone (measured 2026-12-01, News sources).
  const group = (
    <fieldset className={cn('min-w-0', className ?? 'space-y-4')}>
      <legend className={legend}>
        <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {/* A one-word title longer than a phone at the largest text breaks, never overflows. */}
        <span className="min-w-0 [overflow-wrap:anywhere]">{title}</span>
      </legend>
      {children}
    </fieldset>
  );
  if (surface !== 'nested') return group;
  return (
    <div className="min-w-0 rounded-lg border bg-background p-4 [--lia-field-background:var(--color-card)] sm:p-5">
      {group}
    </div>
  );
}
