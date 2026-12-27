'use client';

/**
 * PeerModelBadge — beside a peer's name when an artificial intelligence runs the account.
 *
 * Nobody connects to an account, or keeps a connection, taking it for a person: the search
 * result, the pending request and the connection say it in the same words, before anything
 * is shared.
 */

import { Badge } from '@/components/ui/badge';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { Bot } from '@/lib/icons';

export function PeerModelBadge({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <Badge
      icon={<Bot className="h-3 w-3 shrink-0" aria-hidden="true" />}
      className="h-auto min-h-5 whitespace-normal text-left"
    >
      {t('settings.peers.lived_in_by_a_model')}
    </Badge>
  );
}
