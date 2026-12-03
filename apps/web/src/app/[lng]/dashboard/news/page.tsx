'use client';

import { Suspense } from 'react';
import { NewsPage } from '@/components/news/NewsPage';
import { Skeleton } from '@/components/ui/skeleton';

export default function NewsRoute() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <NewsPage />
    </Suspense>
  );
}
