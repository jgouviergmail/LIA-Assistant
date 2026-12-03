'use client';

import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { ExternalLink } from '@/lib/icons';
import { apiResourceUrl } from '@/lib/utils/api-resource-url';
import type { NewsContentRef } from '@/types/news';

/**
 * The publisher's own page, opened in a new tab: an icon on a card and in the reader's bar,
 * named with its article since several stand side by side.
 *
 * The server authorizes and resolves the original address at the click; opening a list reads
 * no article body and marks nothing read.
 */
export function NewsSourceLink({
  reference,
  title,
  className,
}: {
  reference: NewsContentRef;
  title: string;
  className?: string;
}) {
  const { t } = useTranslation();
  const path = reference.saved_id
    ? `saved/${reference.saved_id}/source`
    : `articles/${reference.article_id}/source?revision_id=${reference.revision_id}`;
  const label = t('news.reader.original_named', { title });
  return (
    <Button variant="ghost" size="icon" asChild className={className}>
      <a
        href={apiResourceUrl(`/api/v1/news/${path}`)}
        target="_blank"
        rel="noopener noreferrer"
        referrerPolicy="no-referrer"
        aria-label={label}
        title={label}
      >
        <ExternalLink aria-hidden="true" />
      </a>
    </Button>
  );
}
