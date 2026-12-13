'use client';

/**
 * The form that makes an external-access key: the person's label for the device, its level,
 * and the « concise answers » option. Creating asks for a recent re-authentication; the
 * secret then shows once, above the list. A cancelled re-authentication says nothing: the
 * person chose to stop.
 */

import { useId, useState } from 'react';

import { ExternalAccessFullStep } from '@/components/settings/ExternalAccessFullStep';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { OptionCard } from '@/components/ui/option-card';
import { Switch } from '@/components/ui/switch';
import type { ExternalAccessState } from '@/hooks/useExternalAccess';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { ApiStepUpError } from '@/lib/api-client';
import { CAPABILITY_DISABLED, getApiCommandErrorCode, getApiErrorCode } from '@/lib/api-error';
import { EXTERNAL_ACCESS_LEVELS, type ExternalAccessLevel } from '@/types/external-access';

const S = 'settings.external_access';
/** The levels a key may take, in the order the screen offers them. */
export const OFFERED_LEVELS: readonly ExternalAccessLevel[] = EXTERNAL_ACCESS_LEVELS;
const LABEL_MAX = 128;
/** The refusals of this screen's own envelope (`detail.code`); anything else is said generally. */
const REFUSALS = new Set(['external_access_key_limit']);

/**
 * The sentence key of a refused act, or `null` when nothing is to be said (a re-authentication
 * the dialog is already asking for).
 *
 * The operator's switch answers in the command envelope, from the route guard
 * (`capability_disabled`) or from the fresh read inside the act (`CAPABILITY_DISABLED`): one
 * sentence for both.
 */
export function refusalOf(error: unknown): string | null {
  if (error instanceof ApiStepUpError) return null;
  if (getApiCommandErrorCode(error)?.toLowerCase() === CAPABILITY_DISABLED) {
    return CAPABILITY_DISABLED;
  }
  const code = getApiErrorCode(error);
  return code && REFUSALS.has(code) ? code : 'generic';
}

export function ExternalAccessKeyForm({
  lng,
  state,
  dispenses,
}: {
  lng: Language;
  state: ExternalAccessState;
  /** The acts a Complete key dispenses here, as the server names them (the second step). */
  dispenses: readonly string[];
}) {
  const { t } = useTranslation(lng);
  const id = useId();
  const [label, setLabel] = useState('');
  const [level, setLevel] = useState<ExternalAccessLevel>('standard');
  const [concise, setConcise] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [stepping, setStepping] = useState(false);
  const typed = label.trim().length > 0;

  async function create() {
    const result = await state.createKey({
      label: label.trim(),
      level,
      concise_answers: concise,
    });
    setRefusal(result.done ? null : refusalOf(result.error));
    if (result.done) setLabel('');
  }

  return (
    <form
      className="space-y-4"
      onSubmit={async event => {
        event.preventDefault();
        if (!typed || state.acting) return;
        // A Complete key is made only after its second step (spec §11.1).
        if (level === 'full') {
          setStepping(true);
          return;
        }
        await create();
      }}
    >
      <Input
        label={t(`${S}.label_label`)}
        placeholder={t(`${S}.label_placeholder`)}
        value={label}
        maxLength={LABEL_MAX}
        onChange={event => setLabel(event.target.value)}
      />
      <fieldset className="grid min-w-0 grid-cols-1 gap-2 lg:grid-cols-3">
        <legend className="mb-2 text-sm font-medium text-foreground">
          {t(`${S}.level_label`)}
        </legend>
        {OFFERED_LEVELS.map(value => (
          <OptionCard
            key={value}
            selected={level === value}
            onClick={() => setLevel(value)}
            aria-labelledby={`${id}-${value}`}
            aria-describedby={`${id}-${value}-summary`}
            className="min-h-14 break-words"
            title={<span id={`${id}-${value}`}>{t(`${S}.levels.${value}.label`)}</span>}
            description={
              <span id={`${id}-${value}-summary`}>{t(`${S}.levels.${value}.summary`)}</span>
            }
          />
        ))}
      </fieldset>
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 space-y-0.5">
          <label htmlFor={`${id}-concise`} className="block text-sm font-medium text-foreground">
            {t(`${S}.concise_label`)}
          </label>
          <p className="text-sm text-muted-foreground">{t(`${S}.concise_description`)}</p>
        </div>
        <Switch id={`${id}-concise`} checked={concise} onCheckedChange={setConcise} />
      </div>
      {refusal && (
        <p role="alert" className="text-sm text-destructive">
          {t(`${S}.errors.${refusal}`)}
        </p>
      )}
      <Button
        type="submit"
        isLoading={state.acting}
        aria-disabled={!typed || state.acting || undefined}
      >
        {t(`${S}.create`)}
      </Button>
      <ExternalAccessFullStep
        lng={lng}
        open={stepping}
        dispenses={dispenses}
        onConfirm={() => {
          setStepping(false);
          void create();
        }}
        onCancel={() => setStepping(false)}
      />
    </form>
  );
}
