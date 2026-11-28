'use client';

import { useEffect, useState } from 'react';
import type { Language } from '@/i18n/settings';
import {
  observeTrainingUsage,
  personalUsage,
  retainPersonalUsage,
  savedPersonalUsage,
  type TrainingPersonalUsage,
} from '@/lib/live/training-usage';
import type { TrainingLiveStart } from '@/lib/live/types';
import { useLiveStore } from '@/stores/liveStore';
import { TheatrePersonalUsage } from './TheatrePersonalUsage';
import type { TrainingPersonalLiveUsage } from '@/types/training';

/** Each connection belongs to this repetition; missing provider figures never become zero. */
export function TheatreLiveUsage({
  retained,
  persisted,
  current,
  lng,
}: {
  retained: readonly TrainingPersonalUsage[] | undefined;
  persisted?: readonly TrainingPersonalLiveUsage[];
  current: TrainingLiveStart | null;
  lng: Language;
}) {
  const meter = useLiveStore(state => state.meter);
  const rates = useLiveStore(state => state.rates);
  const awakeMs = useLiveStore(state => state.awakeMs);
  const liveSince = useLiveStore(state => state.liveSince);
  const sessionId = useLiveStore(state => state.sessionId);
  const [now, setNow] = useState(() => Date.now());
  const active = current?.session_id === sessionId;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  const saved = (retained ?? []).reduce(
    retainPersonalUsage,
    (persisted ?? []).map(savedPersonalUsage)
  );
  const rows =
    current && active
      ? retainPersonalUsage(
          saved,
          personalUsage(
            current,
            observeTrainingUsage({ meter, rates, awakeMs, liveSince }, null, now),
            null
          )
        )
      : saved;
  return <TheatrePersonalUsage rows={rows} lng={lng} />;
}
