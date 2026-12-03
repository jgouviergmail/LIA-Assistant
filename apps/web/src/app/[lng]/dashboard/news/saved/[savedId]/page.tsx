'use client';

import { Suspense } from 'react';
import { NewsReaderRoute } from '@/components/news/NewsReaderRoute';
import { Skeleton } from '@/components/ui/skeleton';

export default function NewsSavedRoute() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <NewsReaderRoute saved />
    </Suspense>
  );
}
