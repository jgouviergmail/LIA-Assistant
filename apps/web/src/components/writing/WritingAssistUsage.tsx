'use client';

import { memo, useEffect, useState } from 'react';
import { RetryButton } from '@/components/ui/retry-button';
import { Disclosure } from '@/components/ui/disclosure';
import { Pagination } from '@/components/ui/pagination';
import { useApiQuery } from '@/hooks/useApiQuery';
import { WRITING_PRIVATE } from '@/hooks/useWriting';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatDate, formatEuro, formatNumber } from '@/lib/format';
import { Coins } from '@/lib/icons';
import { useFigureActivity } from '@/lib/writing/figure-activity';
import type {
  WritingAssistAmounts,
  WritingAssistReceipt,
  WritingAssistUsagePage,
} from '@/types/writing';

const ACCOUNTING_REFRESH_MS = 4000;

function formattedUsage(amount: WritingAssistAmounts, lng: Language) {
  return {
    tokens: formatNumber(amount.tokens, lng),
    cost: formatEuro(Number(amount.cost_eur), 6, lng),
  };
}

/** Memoized: it reads the document's requests, never the words typed beside it. */
export const WritingAssistUsage = memo(function WritingAssistUsage({
  lng,
  endpoint,
  job,
  documentId,
}: {
  lng: Language;
  endpoint: string;
  job?: WritingAssistReceipt;
  /** The document whose requests are listed: its figures settle in another pane. */
  documentId: string;
}) {
  const { t } = useTranslation(lng);
  const [offset, setOffset] = useState(0);
  const figures = useFigureActivity(documentId);
  const { data, loading, refreshing, error, refetch } = useApiQuery<WritingAssistUsagePage>(
    `${endpoint}/usage`,
    {
      componentName: 'WritingAssistUsage',
      config: WRITING_PRIVATE,
      params: { offset },
      // A job that moves adds a measured line, and so does a figure of the document: the
      // same page, re-read in place.
      refreshOn: [job?.id, job?.state, figures],
    }
  );
  const pending = (data?.pending ?? 0) > 0;
  const missing = data ? data.total - data.measured : 0;
  useEffect(() => {
    if (!pending) return;
    const interval = window.setInterval(() => void refetch(), ACCOUNTING_REFRESH_MS);
    return () => window.clearInterval(interval);
  }, [pending, refetch]);

  return (
    <Disclosure
      title={t('writing.usage.total')}
      icon={Coins}
      surface="nested"
      description={
        data && (data.measured > 0 || data.total === 0)
          ? t('writing.usage.amount', formattedUsage(data.totals, lng))
          : undefined
      }
      meta={
        missing > 0 ? (
          <span className="text-xs text-muted-foreground">
            {t('writing.usage.unmeasuredCount', { count: missing })}
          </span>
        ) : undefined
      }
    >
      {error && (
        <div className="flex flex-wrap items-center gap-2">
          <p role="alert" className="text-sm">
            {t('writing.usage.unavailable')}
          </p>
          <RetryButton size="sm" busy={loading || refreshing} onRetry={() => void refetch()}>
            {t('writing.retry')}
          </RetryButton>
        </div>
      )}
      {data && (
        <WritingUsageHistory
          lng={lng}
          data={data}
          currentPage={Math.floor(offset / data.page_size) + 1}
          loading={loading || refreshing}
          onPageChange={page => setOffset((page - 1) * data.page_size)}
        />
      )}
    </Disclosure>
  );
});

function WritingUsageHistory({
  lng,
  data,
  currentPage,
  loading,
  onPageChange,
}: {
  lng: Language;
  data: WritingAssistUsagePage;
  currentPage: number;
  loading: boolean;
  onPageChange: (page: number) => void;
}) {
  const { t } = useTranslation(lng);
  const pages = Math.ceil(data.total / data.page_size);
  return (
    <div className="space-y-2 text-sm" aria-busy={loading}>
      {data.total === 0 && <p>{t('writing.usage.empty')}</p>}
      <ul className="divide-y">
        {data.items.map(item => (
          <li key={item.id} className="space-y-1 py-2">
            <div className="flex flex-wrap justify-between gap-x-2">
              <time dateTime={item.created_at}>
                {formatDate(item.created_at, lng, { dateStyle: 'short', timeStyle: 'short' })}
              </time>
              <span className="text-muted-foreground">
                {item.kind !== 'assist' && `${t(`writing.figure.kind.${item.kind}`)} · `}
                {t(`writing.assistState.${item.state}`)}
              </span>
            </div>
            <p>
              {item.usage
                ? t('writing.usage.amount', formattedUsage(item.usage, lng))
                : t(item.accounting_pending ? 'writing.usage.pending' : 'writing.usage.unmeasured')}
            </p>
          </li>
        ))}
      </ul>
      {pages > 1 && (
        <Pagination currentPage={currentPage} totalPages={pages} onPageChange={onPageChange} />
      )}
    </div>
  );
}
