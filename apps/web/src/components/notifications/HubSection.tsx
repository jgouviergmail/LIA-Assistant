'use client';

/**
 * One section of the notifications hub: a folded block, a page, a total.
 *
 * Each source uses this shell. What they share — and what would drift if each
 * wrote it out — is not only the chrome but the ORDER of the states and the
 * three rules behind them:
 *
 * - the error is checked BEFORE emptiness: "nothing yet" on a failed fetch
 *   tells the reader LIA has been silent, which may be false;
 * - the first-load spinner is keyed on the absence of data, never on `error`
 *   (an error says a read failed, not that nothing is on screen);
 * - the badge carries the EXACT total, so a folded section is choosable and a
 *   cap is stated rather than applied in silence (ADR-185).
 *
 * Folded by design, and folded means UNMOUNTED: `Disclosure` renders
 * children only while open, so no PAGE of rows is fetched for a section nobody
 * opened. `onOpenChange` gates that query.
 *
 * The badge is the exception, and the reason it exists: its total arrives with
 * the hub's single count read, so a folded section is chosen from rather than
 * opened to find out whether it holds anything.
 */

import type { ReactNode, Ref } from 'react';
import type { TFunction } from 'i18next';
import type { LucideIcon } from '@/lib/icons';
import { useTranslation } from 'react-i18next';

import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { Pagination } from '@/components/ui/pagination';
import { Disclosure } from '@/components/ui/disclosure';
import { RetryButton } from '@/components/ui/retry-button';

export interface HubSectionProps {
  controls?: ReactNode;
  onRetry?: () => void;
  icon: LucideIcon;
  summaryRef?: Ref<HTMLElement>;
  /** Already translated. */
  title: string;
  /**
   * What this section holds, in one line, under the title.
   *
   * Load-bearing for the two FUTURE sections: reminders and routines list what
   * is COMING, while the three others list what already reached the reader. A
   * reminder is deleted the moment it fires, so looking for a history there
   * would be looking for something that cannot exist — the subtitle says so
   * instead of letting the reader find out by finding nothing.
   */
  subtitle: string;
  /** Already translated — shown in place of the list when the set is empty. */
  emptyLabel: string;
  /** Already translated — shown in place of the list when the fetch failed. */
  errorLabel: string;
  /**
   * EXACT total over the whole set; also the folded badge.
   *
   * `undefined` means NOT KNOWN YET — the badge then says "—" rather than
   * "0", which would be a claim nobody has verified. It stops being undefined
   * as soon as the hub's single count read lands, so a folded section is
   * choosable without opening it.
   */
  total: number | undefined;
  /**
   * How many of the section's entries are dated on the person's day (owner request
   * 2026-12-18): the instant each row shows — a delivery, a ringing, a next run.
   *
   * From the same read as the hub's total, so it is shown only where that total is
   * the figure on screen; `undefined` says nothing rather than a zero nobody read.
   * Zero is not drawn (owner request 2026-12-18): the badge marks a day with something,
   * so its presence alone sets the sections apart at a glance.
   */
  today?: number;
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  /** True only before the first payload — never on a refetch. */
  firstLoad: boolean;
  loading: boolean;
  error: Error | null;
  /** Whether the section holds anything to render right now. */
  isEmpty: boolean;
  /** Notified on fold/unfold, so the caller can gate its query. */
  onOpenChange: (open: boolean) => void;
  children: ReactNode;
}

export function HubSection({
  icon,
  summaryRef,
  title,
  subtitle,
  emptyLabel,
  errorLabel,
  total,
  today,
  page,
  totalPages,
  onPageChange,
  firstLoad,
  loading,
  error,
  isEmpty,
  onOpenChange,
  children,
  controls,
  onRetry,
}: HubSectionProps) {
  const { t } = useTranslation();
  const figures = hubSectionFigures(total, today, t);

  return (
    <Disclosure
      icon={icon}
      summaryRef={summaryRef}
      titleClassName="whitespace-normal break-words"
      className="rounded-none border-x-0 border-t-0 border-b border-border bg-transparent px-0 last:border-b-0 [&>summary]:min-h-16 [&>summary]:py-4"
      title={title}
      // The NUMBER only: `Disclosure` already wraps whatever it is
      // given in the house pill, and a second styled span nested one pill
      // inside another. "—" while NOTHING is known yet — never "0", which
      // would be a claim nobody has verified.
      badge={figures.badge}
      // Every COUNT wears the primary tint, like every other badge in the app
      // (owner call, 2026-08-04) — a count is information, and a grey pill read
      // as decoration. Zero included: an empty section is a fact, not a
      // different kind of thing.
      //
      // The one exception is the UNKNOWN state, which is not a count at all:
      // "—" stays neutral so it cannot be mistaken for "there is something
      // here".
      badgeClassName={figures.badgeClassName}
      // Said in words beside the day's figure: two bare numbers side by side would
      // leave a screen reader guessing which is which. "—" says nothing it could word.
      badgeLabel={figures.badgeLabel}
      // Visible WHILE FOLDED: it is what the reader chooses from, and it is
      // the only thing telling them that reminders and routines list the
      // FUTURE rather than a history.
      description={subtitle}
      // Just before the total, the number alone (owner request 2026-12-18): a pill a
      // few digits wide leaves the title its room on a phone. The theme's accent
      // FILLED beside the tinted total (owner choice, same day): green says a state,
      // and density, not a new hue, tells the two figures apart in every theme. Its
      // edge keeps the total's box, so the two pills stand one height.
      leadingBadge={figures.dayCount}
      leadingBadgeClassName="border border-primary bg-primary text-primary-foreground"
      leadingBadgeLabel={figures.dayLabel}
      onOpenChange={onOpenChange}
    >
      {controls}
      {error && onRetry && (
        <RetryButton size="sm" busy={loading} onRetry={onRetry}>
          {t('common.retry')}
        </RetryButton>
      )}
      <HubSectionBody
        firstLoad={firstLoad}
        error={error}
        isEmpty={isEmpty}
        loading={loading}
        emptyLabel={emptyLabel}
        errorLabel={errorLabel}
        total={total}
        page={page}
        totalPages={totalPages}
        onPageChange={onPageChange}
      >
        {children}
      </HubSectionBody>
    </Disclosure>
  );
}

/** The section's figures: the exact total, and today's number when the day holds one. */
function hubSectionFigures(total: number | undefined, today: number | undefined, t: TFunction) {
  // A badge for a day with something only: a zero beside every quiet section drowned
  // the ones that hold something today.
  const dayCount = today !== undefined && today > 0 ? today : undefined;
  const known = total !== undefined;
  return {
    // The NUMBER only: `Disclosure` already wraps whatever it is given in the house pill.
    // "—" while NOTHING is known yet — never "0", a claim nobody has verified.
    badge: known ? total : '—',
    // Every COUNT wears the primary tint; the UNKNOWN "—" stays neutral, never read as a count.
    badgeClassName: known ? 'border border-primary/20 bg-primary/10 text-primary' : undefined,
    badgeLabel: known ? t('notifications_hub.total_count', { count: total }) : undefined,
    dayCount,
    dayLabel:
      dayCount === undefined ? undefined : t('notifications_hub.today_count', { count: dayCount }),
  };
}

interface HubSectionBodyProps {
  firstLoad: boolean;
  error: Error | null;
  isEmpty: boolean;
  loading: boolean;
  emptyLabel: string;
  errorLabel: string;
  total: number | undefined;
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  children: ReactNode;
}

/** The section's states, in their order: first load, failure, emptiness, the rows. */
function HubSectionBody({
  firstLoad,
  error,
  isEmpty,
  loading,
  emptyLabel,
  errorLabel,
  total,
  page,
  totalPages,
  onPageChange,
  children,
}: HubSectionBodyProps) {
  const { t } = useTranslation();
  return (
    <>
      {firstLoad ? (
        <div className="flex justify-center py-6">
          <LoadingSpinner className="h-5 w-5" />
        </div>
      ) : error && isEmpty ? (
        // BEFORE emptiness, deliberately: see the note at the top.
        <p role="alert" className="text-sm text-destructive">
          {errorLabel}
        </p>
      ) : isEmpty ? (
        <p className="text-sm italic text-muted-foreground">{emptyLabel}</p>
      ) : (
        <div className="min-w-0 space-y-4" aria-busy={loading || undefined}>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {errorLabel}
            </p>
          )}
          {children}
          {totalPages > 1 && (
            <Pagination
              currentPage={page}
              totalPages={totalPages}
              onPageChange={onPageChange}
              totalItems={total ?? 0}
              loading={loading}
              variant="centered"
              labels={{
                previous: t('common.previous'),
                next: t('common.next'),
                pageInfo: (current, count) =>
                  t('notifications_hub.page_info', { current, total: count }),
                totalItems: count => t('notifications_hub.total_items', { count }),
              }}
            />
          )}
        </div>
      )}
    </>
  );
}
