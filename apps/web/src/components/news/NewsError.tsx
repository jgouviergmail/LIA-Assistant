'use client';
import { useTranslation } from 'react-i18next';
import { InfoBox } from '@/components/ui/info-box';
import { newsErrorKey } from '@/lib/news/errors';

export function NewsError({ error }: { error: unknown }) {
  const { t } = useTranslation();
  return error ? (
    <InfoBox variant="error" role="alert">
      {t(newsErrorKey(error))}
    </InfoBox>
  ) : null;
}
