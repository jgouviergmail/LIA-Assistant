'use client';

import { useState, useSyncExternalStore } from 'react';
import { trainingDeparture } from '@/lib/live/training-departure';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { useLiveStore } from '@/stores/liveStore';

/** A failed local close remains actionable after returning from another route. */
export function TheatreDeparture({ ownerId, lng }: { ownerId: string; lng: Language }) {
  const { t } = useTranslation(lng);
  const owner = useSyncExternalStore(
    trainingDeparture.subscribe,
    trainingDeparture.owner,
    () => null
  );
  const [busy, setBusy] = useState(false);
  const status = useLiveStore(state => state.status);
  if (owner !== ownerId || !['ending', 'ended'].includes(status)) return null;
  return (
    <Button
      variant="outline"
      aria-disabled={busy}
      onClick={() => {
        if (busy) return;
        setBusy(true);
        void trainingDeparture.close(ownerId).finally(() => setBusy(false));
      }}
    >
      {t('theatre.live.retry_close')}
    </Button>
  );
}
