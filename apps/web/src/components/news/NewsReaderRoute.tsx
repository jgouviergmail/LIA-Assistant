'use client';

import { useParams, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { useTranslation } from 'react-i18next';
import { languageOf } from '@/i18n/settings';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { isNewsIdentity } from '@/lib/news/navigation';
import type { NewsContentRef } from '@/types/news';
import { NewsReader } from './NewsReader';

export function NewsReaderRoute({ saved = false }: { saved?: boolean }) {
  const params = useParams<{ lng: string; articleId?: string; savedId?: string }>();
  const query = useSearchParams();
  const { t } = useTranslation();
  const lng = languageOf(params.lng);
  const id = saved ? params.savedId : params.articleId;
  const revision = query.get('revision');
  const reference: NewsContentRef | null =
    id && isNewsIdentity(id) && saved
      ? { saved_id: id }
      : id && isNewsIdentity(id) && revision && isNewsIdentity(revision)
        ? { article_id: id, revision_id: revision }
        : null;
  if (!reference)
    return (
      <InfoBox variant="error">
        <p>{t('news.errors.not_found')}</p>
        <Button variant="outline" asChild>
          <Link href={`/${lng}/dashboard/news`}>{t('news.reader.back')}</Link>
        </Button>
      </InfoBox>
    );
  return <NewsReader key={`${id}:${revision}:${lng}`} reference={reference} lng={lng} />;
}
