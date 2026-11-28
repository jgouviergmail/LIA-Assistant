'use client';

import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useAuth } from '@/hooks/useAuth';
import { useApiQuery } from '@/hooks/useApiQuery';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TrainingMailHandoff } from '@/types/training';
import type { ComposerSlot } from './useMailScreen';

/** Only the opaque identity crosses routes. A busy composition is never replaced. */
export function TrainingMailArrival({ slot, lng }: { slot: ComposerSlot; lng: Language }) {
  const search = useSearchParams();
  const { user } = useAuth();
  const identity = search.get('training_handoff');
  if (!identity || !user?.is_active) return null;
  return (
    <OwnedArrival
      key={`${user.id}:${identity}`}
      identity={identity}
      owner={user.id}
      slot={slot}
      lng={lng}
    />
  );
}

function OwnedArrival({
  identity,
  owner,
  slot,
  lng,
}: {
  identity: string;
  owner: string;
  slot: ComposerSlot;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const [transferred, setTransferred] = useState(false);
  const opened = useRef(false);
  const busy = slot.composer !== null;
  const query = useApiQuery<TrainingMailHandoff>(
    `/training/mail-handoffs/${encodeURIComponent(identity)}`,
    {
      componentName: 'TrainingMailArrival',
      config: { cache: 'no-store' },
      onSuccess: value => {
        if (
          opened.current ||
          busy ||
          value.state !== 'ready' ||
          value.body === null ||
          value.id !== identity
        )
          return;
        if (Date.parse(value.expires_at) <= Date.parse(value.server_now)) return;
        opened.current = true;
        setTransferred(true);
        slot.compose({
          kind: 'new',
          body: value.body,
          html: value.html ?? undefined,
          training: {
            id: value.id,
            owner_id: owner,
            expires_at: value.expires_at,
            server_now: value.server_now,
            poll_seconds: value.poll_seconds,
          },
        });
      },
    }
  );
  const { refetch } = query;
  const wasBusy = useRef(busy);
  useEffect(() => {
    const becameFree = wasBusy.current && !busy;
    wasBusy.current = busy;
    if (becameFree && !opened.current) void refetch();
  }, [busy, refetch]);
  if (transferred) return null;
  if (slot.composer?.target.kind === 'new' && slot.composer.target.training?.id === identity)
    return null;
  const state = query.data?.state;
  const key = query.error
    ? 'unavailable'
    : state === 'saved'
      ? 'saved'
      : state === 'running' || state === 'unknown'
        ? 'unknown'
        : busy
          ? 'busy'
          : 'checking';
  return (
    <p role="status" className="text-sm text-muted-foreground">
      {t(`theatre.mail.status.${key}`)}
    </p>
  );
}
