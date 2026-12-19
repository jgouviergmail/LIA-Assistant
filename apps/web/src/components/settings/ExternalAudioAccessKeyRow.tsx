'use client';

/**
 * One Audio Direct key in the list: the person's name for the device, the key's first
 * characters, when it was made and last used. Rotating gives a new secret on the same key (a
 * re-authentication asked first); revoking stops it at once — the device's next request is
 * refused.
 */

import { useState } from 'react';

import { refusalOf } from '@/components/settings/ExternalAccessKeyForm';
import { RowActions } from '@/components/ui/row-actions';
import type { ExternalAudioAccessState } from '@/hooks/useExternalAudioAccess';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { RotateCw, Trash2 } from '@/lib/icons';
import type { ExternalAccessAct } from '@/types/external-access';
import type { ExternalAudioAccessKey } from '@/types/external-audio-access';

const S = 'settings.external_audio_access';

export function ExternalAudioAccessKeyRow({
  lng,
  entry,
  state,
  editable,
}: {
  lng: Language;
  entry: ExternalAudioAccessKey;
  state: ExternalAudioAccessState;
  /** The operator's door: closed, the key is never given a new secret, only revoked. */
  editable: boolean;
}) {
  const { t } = useTranslation(lng);
  const [refusal, setRefusal] = useState<string | null>(null);
  const created = t(`${S}.created_on`, {
    date: formatDate(entry.created_at, lng, { dateStyle: 'medium' }),
  });
  const lastUsed = entry.last_used_at
    ? t(`${S}.last_used_on`, { date: formatDate(entry.last_used_at, lng, { dateStyle: 'medium' }) })
    : t(`${S}.never_used`);

  const settle = (result: ExternalAccessAct) =>
    setRefusal(result.done ? null : refusalOf(result.error));

  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      <div className="min-w-0 flex-1 space-y-0.5">
        <p className="break-words text-sm font-medium text-foreground">{entry.label}</p>
        <p className="text-xs text-muted-foreground">
          <code className="break-all">{entry.prefix}…</code>
        </p>
        <p className="text-xs text-muted-foreground">
          {created} · {lastUsed}
        </p>
        {refusal && (
          <p role="alert" className="text-xs text-destructive">
            {t(`${S}.errors.${refusal}`)}
          </p>
        )}
      </div>
      <RowActions
        menuLabel={t(`${S}.actions_named`, { label: entry.label })}
        actions={[
          ...(editable
            ? [
                {
                  key: 'rotate',
                  label: t(`${S}.rotate`),
                  icon: RotateCw,
                  blocked: state.acting,
                  onSelect: async () => settle(await state.rotateKey(entry.id)),
                },
              ]
            : []),
          {
            key: 'revoke',
            label: t(`${S}.revoke`),
            icon: Trash2,
            tone: 'destructive' as const,
            blocked: state.acting,
            onSelect: async () => settle(await state.revokeKey(entry.id)),
          },
        ]}
      />
    </li>
  );
}
