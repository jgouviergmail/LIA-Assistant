'use client';

import { Skeleton } from '@/components/ui/skeleton';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import { NEWS_MAGAZINE_WIDE_QUERY, type NewsLayout } from '@/lib/news/presentation';
import { cn } from '@/lib/utils';

/** The front of a magazine being read: its sheet, its edition, its lead, its side cells, its row. */
function MagazineSkeleton() {
  const columns = useMediaQuery(NEWS_MAGAZINE_WIDE_QUERY) ? 4 : 3;
  return (
    <div
      aria-hidden="true"
      className="rounded-surface border bg-card p-6 shadow-[var(--lia-shadow-sm)] xl:p-8"
    >
      <Skeleton className="mx-auto mb-8 h-4 w-80 max-w-full" />
      <div className={cn('grid gap-x-10 gap-y-8', columns === 4 ? 'grid-cols-4' : 'grid-cols-3')}>
        <div className="col-span-2 space-y-4">
          <Skeleton className="aspect-[3/2] w-full" />
          <Skeleton className="h-9 w-11/12" />
          <Skeleton className="h-9 w-2/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-5/6" />
        </div>
        {Array.from({ length: columns - 2 }, (_, index) => (
          <div key={index} className="space-y-6">
            <Skeleton className="aspect-[3/2] w-full" />
            <Skeleton className="h-5 w-full" />
            <Skeleton className="h-5 w-full" />
            <Skeleton className="h-5 w-4/5" />
          </div>
        ))}
        {Array.from({ length: columns }, (_, index) => (
          <div key={`row-${index}`} className="space-y-3">
            <Skeleton className="aspect-[3/2] w-full" />
            <Skeleton className="h-5 w-full" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        ))}
      </div>
    </div>
  );
}

/** The shape of a page being read, in the layout it will be drawn in. */
export function NewsFeedSkeleton({ layout }: { layout: NewsLayout }) {
  if (layout === 'magazine') return <MagazineSkeleton />;
  if (layout === 'list') {
    return (
      <div className="space-y-2" aria-hidden="true">
        {Array.from({ length: 5 }, (_, index) => (
          <Skeleton key={index} className="h-24 w-full" />
        ))}
      </div>
    );
  }
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-hidden="true">
      {Array.from({ length: 6 }, (_, index) => (
        <Skeleton key={index} className="aspect-[4/3] w-full" />
      ))}
    </div>
  );
}
