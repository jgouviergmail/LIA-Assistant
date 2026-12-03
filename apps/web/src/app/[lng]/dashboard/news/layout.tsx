'use client';

import type { ReactNode } from 'react';
import { NewsVisit } from '@/components/news/NewsVisit';
import { FeatureErrorBoundary } from '@/components/errors';

export default function NewsLayout({ children }: { children: ReactNode }) {
  return (
    <FeatureErrorBoundary feature="news">
      <NewsVisit>{children}</NewsVisit>
    </FeatureErrorBoundary>
  );
}
