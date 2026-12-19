'use client';

/**
 * Settings › Permissions (ADR-418): what LIA does without asking, act by act and target by
 * target.
 *
 * Every grant that holds is listed with where it was made (a card's « Confirm and stop
 * asking », or typed here) and can be revoked at once — revoking only makes LIA ask more, so
 * it asks nothing. A grant is typed here too: an act, the kind of target it takes, the target;
 * before it is made, the page lists what LIA will no longer ask about and says the person
 * stays responsible (ADR-368 §6). With the operator's switch off the grants stay listed and
 * revocable, and none is added. The acts and the kinds come from the server; their words from
 * `settings.act_authorizations`.
 */

import { useState } from 'react';

import { SettingsSection } from '@/components/settings/SettingsSection';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { NativeSelect } from '@/components/ui/native-select';
import { RetryButton } from '@/components/ui/retry-button';
import { RowActions } from '@/components/ui/row-actions';
import { Skeleton } from '@/components/ui/skeleton';
import { useActAuthorizations, type ActAuthorizationsState } from '@/hooks/useActAuthorizations';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { getApiErrorCode } from '@/lib/api-error';
import { formatDate } from '@/lib/format';
import { ShieldCheck, ShieldOff } from '@/lib/icons';
import type { BaseSettingsProps } from '@/types/settings';
import type { ActAuthorization, ActAuthorizationPage } from '@/types/act-authorizations';

const SECTION = 'settings.act_authorizations';
const OWN = 'own';
/** The refusals the server names (`authority/errors.py`); anything else is said generally. */
const REFUSALS = new Set([
  'act_authorizations_disabled',
  'act_target_kind_not_taken',
  'act_target_unreadable',
]);

function useTargetLabel(lng: Language): (kind: string, target: string) => string {
  const { t } = useTranslation(lng);
  return (kind, target) => (kind === OWN ? t(`${SECTION}.own_space`) : target);
}

function refusalOf(error: unknown): string {
  const code = getApiErrorCode(error);
  return code && REFUSALS.has(code) ? code : 'generic';
}

function GrantRow({
  lng,
  grant,
  state,
}: {
  lng: Language;
  grant: ActAuthorization;
  state: ActAuthorizationsState;
}) {
  const { t } = useTranslation(lng);
  const targetLabel = useTargetLabel(lng);
  const [failed, setFailed] = useState(false);
  const act = t(`${SECTION}.acts.${grant.act}`);
  const target = targetLabel(grant.target_kind, grant.target);
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      {/* `flex-1`: a long target shrinks the facts, never sends the actions below them. */}
      <div className="min-w-0 flex-1 space-y-0.5">
        <p className="text-sm font-medium text-foreground">{act}</p>
        <p className="break-words text-sm text-foreground">{target}</p>
        <p className="text-xs text-muted-foreground">
          {t(`${SECTION}.granted_${grant.granted_from === 'card' ? 'card' : 'settings'}`, {
            date: formatDate(grant.created_at, lng, { dateStyle: 'medium' }),
          })}
        </p>
        {failed && (
          <p role="alert" className="text-xs text-destructive">
            {t(`${SECTION}.errors.revoke`)}
          </p>
        )}
      </div>
      <RowActions
        menuLabel={t(`${SECTION}.row_menu`, { act, target })}
        actions={[
          {
            key: 'revoke',
            label: t(`${SECTION}.revoke_named`, { act, target }),
            menuText: t(`${SECTION}.revoke`),
            icon: ShieldOff,
            tone: 'destructive',
            onSelect: () => {
              if (state.acting) return;
              void state.revoke(grant.id).then(result => setFailed(!result.done));
            },
          },
        ]}
      />
    </li>
  );
}

/** The target kinds an act takes, as the server listed them. */
function kindsOf(page: ActAuthorizationPage, act: string): string[] {
  return page.acts.find(entry => entry.act === act)?.target_kinds ?? [];
}

/** The kind the person chose while the act takes it, else the act's first. */
function kindIn(kinds: string[], chosen: string | null): string {
  if (chosen && kinds.includes(chosen)) return chosen;
  return kinds[0] ?? '';
}

/**
 * The step before a typed grant is made (ADR-368 §6): what LIA will no longer ask about, and
 * that the person stays responsible.
 */
function GrantConfirmation({
  lng,
  act,
  target,
  acting,
  onConfirm,
  onCancel,
}: {
  lng: Language;
  act: string;
  target: string;
  acting: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-2 rounded-lg border border-border bg-muted/40 p-3 text-sm">
      <p className="font-medium text-foreground">{t('chat.hitl.standing.title')}</p>
      <p className="text-foreground">{t(`${SECTION}.acts.${act}`)}</p>
      <p className="break-words text-foreground">{target}</p>
      <p className="text-muted-foreground">{t('chat.hitl.standing.responsible')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          size="sm"
          isLoading={acting}
          aria-disabled={acting || undefined}
          onClick={() => {
            if (!acting) onConfirm();
          }}
        >
          {t(`${SECTION}.confirm_add`)}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
      </div>
    </div>
  );
}

/** The target to type — none for the own space, which has one form. */
function TargetField({
  lng,
  kind,
  target,
  refusal,
  onChange,
}: {
  lng: Language;
  kind: string;
  target: string;
  refusal: string | null;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslation(lng);
  if (kind === OWN) {
    return <p className="pb-2 text-sm text-muted-foreground">{t(`${SECTION}.own_space`)}</p>;
  }
  return (
    <Input
      label={t(`${SECTION}.target_kinds.${kind}`)}
      placeholder={t(`${SECTION}.placeholders.${kind}`)}
      value={target}
      onChange={event => onChange(event.target.value)}
      error={refusal ? t(`${SECTION}.errors.${refusal}`) : undefined}
    />
  );
}

function AddGrantForm({
  lng,
  page,
  state,
}: {
  lng: Language;
  page: ActAuthorizationPage;
  state: ActAuthorizationsState;
}) {
  const { t } = useTranslation(lng);
  const targetLabel = useTargetLabel(lng);
  const [act, setAct] = useState(page.acts[0]?.act ?? '');
  const kinds = kindsOf(page, act);
  const [kindChosen, setKindChosen] = useState<string | null>(null);
  const kind = kindIn(kinds, kindChosen);
  const [target, setTarget] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const typed = kind === OWN || target.trim().length > 0;

  const grant = async () => {
    const result = await state.grant({ act, target_kind: kind, target: target.trim() });
    setConfirming(false);
    setRefusal(result.done ? null : refusalOf(result.error));
    if (result.done) setTarget('');
  };

  if (confirming) {
    return (
      <GrantConfirmation
        lng={lng}
        act={act}
        target={targetLabel(kind, target.trim())}
        acting={state.acting}
        onConfirm={() => void grant()}
        onCancel={() => setConfirming(false)}
      />
    );
  }

  return (
    <form
      className="grid gap-3 sm:grid-cols-[1fr_1fr_2fr_auto] sm:items-end"
      onSubmit={event => {
        event.preventDefault();
        if (!typed) return;
        setRefusal(null);
        setConfirming(true);
      }}
    >
      <NativeSelect
        label={t(`${SECTION}.act_label`)}
        value={act}
        onChange={event => {
          setAct(event.target.value);
          setKindChosen(null);
        }}
      >
        {page.acts.map(entry => (
          <option key={entry.act} value={entry.act}>
            {t(`${SECTION}.acts.${entry.act}`)}
          </option>
        ))}
      </NativeSelect>
      <NativeSelect
        label={t(`${SECTION}.kind_label`)}
        value={kind}
        onChange={event => setKindChosen(event.target.value)}
      >
        {kinds.map(entry => (
          <option key={entry} value={entry}>
            {t(`${SECTION}.target_kinds.${entry}`)}
          </option>
        ))}
      </NativeSelect>
      <TargetField lng={lng} kind={kind} target={target} refusal={refusal} onChange={setTarget} />
      <Button type="submit" size="sm" aria-disabled={!typed || undefined}>
        {t(`${SECTION}.add`)}
      </Button>
      {kind === OWN && refusal && (
        <p role="alert" className="text-xs text-destructive sm:col-span-4">
          {t(`${SECTION}.errors.${refusal}`)}
        </p>
      )}
    </form>
  );
}

function GrantsBody({
  lng,
  page,
  state,
}: {
  lng: Language;
  page: ActAuthorizationPage;
  state: ActAuthorizationsState;
}) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-5" aria-busy={state.refreshing || undefined}>
      {!page.enabled && <p className="text-sm text-muted-foreground">{t(`${SECTION}.disabled`)}</p>}
      {page.total === 0 ? (
        <p className="text-sm text-muted-foreground">{t(`${SECTION}.empty`)}</p>
      ) : (
        <ul className="divide-y divide-border" aria-label={t(`${SECTION}.list_label`)}>
          {page.grants.map(grant => (
            <GrantRow key={grant.id} lng={lng} grant={grant} state={state} />
          ))}
        </ul>
      )}
      {page.enabled && (
        <div className="space-y-2">
          <p className="text-sm font-medium text-foreground">{t(`${SECTION}.add_title`)}</p>
          <AddGrantForm lng={lng} page={page} state={state} />
        </div>
      )}
    </div>
  );
}

export function ActAuthorizationsSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const state = useActAuthorizations();
  let body;
  if (state.page) {
    body = <GrantsBody lng={lng} page={state.page} state={state} />;
  } else if (state.error) {
    body = (
      <div className="flex items-center gap-3">
        <p className="text-sm text-muted-foreground">{t('common.error')}</p>
        <RetryButton
          type="button"
          size="sm"
          busy={state.loading}
          onRetry={() => void state.retry()}
        >
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else {
    body = <Skeleton className="h-32 w-full" label={t(`${SECTION}.loading`)} />;
  }
  return (
    <SettingsSection
      value="act-authorizations"
      title={t('settings.act_authorizations.title')}
      description={t('settings.act_authorizations.description')}
      icon={ShieldCheck}
    >
      {body}
    </SettingsSection>
  );
}
