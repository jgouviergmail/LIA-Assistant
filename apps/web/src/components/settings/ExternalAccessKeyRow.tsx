'use client';

/**
 * One external-access key in the list: the person's label, the key's first characters, its
 * level, when it was made and last used, and the « concise answers » option. Its level changes
 * in place (re-authentication asked; raising it to Complete passes its second step first);
 * rotating gives a new secret on the same key; revoking stops it at once — the next call of the
 * device is refused.
 */

import { useState } from 'react';

import { OFFERED_LEVELS, refusalOf } from '@/components/settings/ExternalAccessKeyForm';
import { ExternalAccessFullStep } from '@/components/settings/ExternalAccessFullStep';
import { NativeSelect } from '@/components/ui/native-select';
import { RowActions } from '@/components/ui/row-actions';
import { Switch } from '@/components/ui/switch';
import type { ExternalAccessState } from '@/hooks/useExternalAccess';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { RotateCw, Trash2 } from '@/lib/icons';
import {
  EXTERNAL_ACCESS_LEVELS,
  type ExternalAccessAct,
  type ExternalAccessKey,
  type ExternalAccessLevel,
} from '@/types/external-access';

const S = 'settings.external_access';

function isLevel(value: string): value is ExternalAccessLevel {
  return (EXTERNAL_ACCESS_LEVELS as readonly string[]).includes(value);
}

export function ExternalAccessKeyRow({
  lng,
  entry,
  state,
  editable,
  dispenses,
}: {
  lng: Language;
  entry: ExternalAccessKey;
  state: ExternalAccessState;
  editable: boolean;
  /** The acts a Complete key dispenses here, as the server names them (the second step). */
  dispenses: readonly string[];
}) {
  const { t } = useTranslation(lng);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [stepping, setStepping] = useState(false);
  const levelLabel = isLevel(entry.level) ? t(`${S}.levels.${entry.level}.label`) : entry.level;
  const created = t(`${S}.created_on`, {
    date: formatDate(entry.created_at, lng, { dateStyle: 'medium' }),
  });
  const lastUsed = entry.last_used_at
    ? t(`${S}.last_used_on`, { date: formatDate(entry.last_used_at, lng, { dateStyle: 'medium' }) })
    : t(`${S}.never_used`);
  const conciseId = `external-access-concise-${entry.id}`;

  const settle = (result: ExternalAccessAct) =>
    setRefusal(result.done ? null : refusalOf(result.error));

  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      <div className="min-w-0 flex-1 space-y-2">
        <div className="space-y-0.5">
          <p className="break-words text-sm font-medium text-foreground">{entry.label}</p>
          <p className="text-xs text-muted-foreground">
            <code className="break-all">{entry.prefix}…</code> · {levelLabel}
          </p>
          <p className="text-xs text-muted-foreground">
            {created} · {lastUsed}
          </p>
        </div>
        {editable && (
          <div className="flex flex-wrap items-end gap-4">
            <div className="w-48 shrink-0">
              <NativeSelect
                label={t(`${S}.level_label`)}
                value={entry.level}
                aria-disabled={state.acting || undefined}
                onChange={async event => {
                  const next = event.target.value;
                  if (state.acting || !isLevel(next) || next === entry.level) return;
                  // Raised to Complete only after its second step (spec §4.3, §11.1).
                  if (next === 'full') {
                    setStepping(true);
                    return;
                  }
                  settle(await state.changeLevel(entry.id, next));
                }}
              >
                {OFFERED_LEVELS.map(value => (
                  <option key={value} value={value}>
                    {t(`${S}.levels.${value}.label`)}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <div className="flex items-center gap-2 pb-2">
              <Switch
                id={conciseId}
                checked={entry.concise_answers}
                busy={state.acting}
                onCheckedChange={async checked => settle(await state.setConcise(entry.id, checked))}
              />
              <label htmlFor={conciseId} className="text-sm text-foreground">
                {t(`${S}.concise_label`)}
              </label>
            </div>
          </div>
        )}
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
      <ExternalAccessFullStep
        lng={lng}
        open={stepping}
        dispenses={dispenses}
        onConfirm={async () => {
          setStepping(false);
          settle(await state.changeLevel(entry.id, 'full'));
        }}
        onCancel={() => setStepping(false)}
      />
    </li>
  );
}
