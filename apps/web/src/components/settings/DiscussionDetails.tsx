'use client';

import { useState } from 'react';
import { Info } from '@/lib/icons';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { useTranslation } from '@/i18n/client';
import { getIntlLocale, type Language } from '@/i18n/settings';
import { Disclosure } from '@/components/ui/disclosure';
import { ListSkeleton } from '@/components/ui/skeleton';
import { discussionOpeningSchema, type DiscussionOpening } from '@/types/proactive-discussions';

export function DiscussionDetails({ lng, id }: { lng: Language; id: string }) {
  const { t } = useTranslation(lng);
  const [open, setOpen] = useState(false);
  const query = useApplicationAccountQuery<DiscussionOpening>(
    `/proactive-discussions/openings/${id}`,
    'DiscussionDetails',
    open,
    undefined,
    { decode: discussionOpeningSchema }
  );
  const opening = query.data;
  return (
    <Disclosure
      title={t('discussions.details_title')}
      icon={Info}
      surface="nested"
      onOpenChange={setOpen}
    >
      <div className="space-y-2 text-xs text-muted-foreground">
        <p>{t('discussions.details_hint')}</p>
        {query.loading && !opening && <ListSkeleton rows={1} label={t('common.loading')} />}
        {query.error && <p role="alert">{t('discussions.details_read_error')}</p>}
        {opening && (
          <>
            {opening.reason && <p className="break-words">{opening.reason}</p>}
            <ul className="space-y-1">
              {opening.evidence.map((proof, index) => (
                <li key={`${proof.source}-${index}`}>
                  {t(`discussions.sources.${proof.source}`)} ·{' '}
                  {new Date(proof.observed_at).toLocaleDateString(getIntlLocale(lng))}
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Disclosure>
  );
}
