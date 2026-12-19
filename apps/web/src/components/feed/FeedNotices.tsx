'use client';

/**
 * What the feed says of its sources (ADR-292, ADR-185): a source that could not be read is
 * named — never read as « nothing new » —, a guide or a catalogue being prepared says so (the
 * feed's update asks Media to prepare both: the first of the two pages visited prepares them),
 * and a cut says the oldest cards were left out.
 */
import { useTranslation } from 'react-i18next';

import { Alert } from '@/components/ui/alert';
import { languageOf } from '@/i18n/settings';
import type { FeedKind, FeedKindTotal } from '@/lib/feed/schemas';
import { formatList } from '@/lib/format';

export interface FeedNoticesProps {
  totals: readonly FeedKindTotal[];
  cut: boolean;
}

export function FeedNotices({ totals, cut }: FeedNoticesProps) {
  const { t, i18n } = useTranslation();
  const named = (kinds: FeedKind[]) =>
    formatList(
      kinds.map(kind => t(`feed.kinds.${kind}`)),
      languageOf(i18n.language)
    );
  const unread = totals.filter(total => total.status === 'unavailable').map(total => total.kind);
  const preparing = totals.filter(total => total.note === 'preparing').map(total => total.kind);
  const partial = totals
    .filter(total => total.status !== 'unavailable' && total.truncated)
    .map(total => total.kind);
  if (!unread.length && !preparing.length && !partial.length && !cut) return null;
  return (
    <div className="space-y-2">
      {unread.length > 0 ? (
        <Alert variant="warning">{t('feed.notices.unread', { kinds: named(unread) })}</Alert>
      ) : null}
      {preparing.length > 0 ? (
        <Alert variant="info">{t('feed.notices.preparing', { kinds: named(preparing) })}</Alert>
      ) : null}
      {partial.length > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t('feed.notices.partial', { kinds: named(partial) })}
        </p>
      ) : null}
      {cut ? <p className="text-xs text-muted-foreground">{t('feed.notices.cut')}</p> : null}
    </div>
  );
}
