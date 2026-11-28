import type { ReactNode } from 'react';
import { CalendarDays, type LucideIcon } from '@/lib/icons';
import { HeadingRule } from '@/components/ui/heading-rule';
import { cn } from '@/lib/utils';

interface TimelineGroupProps {
  headingId: string;
  heading: ReactNode;
  icon: LucideIcon;
  marker?: ReactNode;
  /**
   * What acts on the group (a day's deletion), under its title on a phone and beside it from
   * `sm`: never inside the heading, so the icon stands before the date alone and the heading
   * is named by its words alone.
   */
  aside?: ReactNode;
  level: 2 | 3 | 4;
  /** Day and period hierarchy can appear below a page or a settings heading. */
  presentation?: 'day' | 'period';
  children: ReactNode;
  className?: string;
}

/** Named temporal section. Its caller supplies the grouping, order, dates and page boundary. */
export function TimelineGroup({
  headingId,
  heading,
  icon: Icon,
  marker,
  aside,
  level,
  presentation = level === 2 ? 'day' : 'period',
  children,
  className,
}: TimelineGroupProps) {
  const Heading = level === 2 ? 'h2' : level === 3 ? 'h3' : 'h4';
  const title = (
    <Heading
      id={headingId}
      className={cn(
        'flex min-w-0 items-center gap-2',
        presentation === 'day'
          ? 'text-base font-semibold'
          : 'text-xs font-medium text-muted-foreground'
      )}
    >
      <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
      {heading}
    </Heading>
  );
  return (
    <section aria-labelledby={headingId} className={cn('min-w-0 space-y-3', className)}>
      <div className="flex min-w-0 items-center gap-3">
        {marker}
        {aside ? (
          <div className="flex min-w-0 flex-1 flex-col items-start gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
            {title}
            {aside}
          </div>
        ) : (
          title
        )}
        {presentation === 'period' && <HeadingRule />}
      </div>
      {children}
    </section>
  );
}

interface TimelineDayGroupProps extends Pick<
  TimelineGroupProps,
  'headingId' | 'heading' | 'aside' | 'level' | 'children'
> {
  dayNumber: string | null;
  month: string | null;
  /**
   * The frame's ground. A day framed inside a card-coloured panel (the SMS
   * archive's fold) takes the page's background so the two still alternate.
   */
  surface?: 'card' | 'background';
}

/** Shared civil-day marker and collection frame for meetings and recent calls. */
export function TimelineDayGroup({
  dayNumber,
  month,
  surface = 'card',
  children,
  ...props
}: TimelineDayGroupProps) {
  return (
    <TimelineGroup
      {...props}
      icon={CalendarDays}
      presentation="day"
      marker={
        dayNumber &&
        month && (
          // As tall as what it dates: the title, and the action under it on a phone.
          <span
            aria-hidden="true"
            className="flex min-h-12 w-12 shrink-0 flex-col items-center justify-center self-stretch rounded-lg border border-primary/15 bg-primary/8 text-primary"
          >
            <span className="text-lg font-semibold leading-5">{dayNumber}</span>
            <span className="text-[10px] font-medium uppercase">{month}</span>
          </span>
        )
      }
    >
      <div
        className={cn(
          'overflow-hidden rounded-surface border border-border shadow-sm',
          surface === 'card' ? 'bg-card' : 'bg-background'
        )}
      >
        {children}
      </div>
    </TimelineGroup>
  );
}
