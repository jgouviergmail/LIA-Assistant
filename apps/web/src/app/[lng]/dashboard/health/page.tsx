'use client';

import { HealthMetricsPage } from '@/components/health_metrics/HealthMetricsPage';
import { useLanguageParam } from '@/hooks/useLanguageParam';

/** The personal health page reached from the header's personal development menu. */
export default function HealthPage({ params }: { params: Promise<{ lng: string }> }) {
  const lng = useLanguageParam(params);
  return <HealthMetricsPage lng={lng} />;
}
