'use client';

/**
 * SandboxEgressSettings — what a sandbox script or a skill's command may reach
 * on the network, and the permissions the person gave (ADR-298, ADR-327 lot 3).
 *
 * Two lists. « Reachable without asking »: the hosts of the person's own
 * API-key connectors (a credential travels, swapped by the proxy) and the
 * operator's allowlist — read-only, they come from elsewhere. « Your
 * permissions »: every host the person allowed — from a chat question, or
 * here, since a turn in Pipeline mode or a routine cannot ask — with the one
 * thing they edit (with or without the turn's data) and a revoke; the next
 * run that declares the host asks again. The cap is drawn as a gauge because
 * it is enforced: past it an approval holds for its run only, and a host
 * typed here is refused. The form exists only where the instance ASKS: the
 * operator's switch closes both doors, the card and the form.
 *
 * Both lists fold, CLOSED on arrival (`Disclosure`): the section reads as an
 * index — two titles, each with what it holds and its exact count — and the
 * form lives inside the permissions fold, since adding a host creates one.
 * What explains the feature (the section description, the instance's refusal
 * to ask) stays above the folds.
 *
 * Renders nothing when the instance flag is off or the surface is unavailable
 * (the OpenLoops precedent); gated in `settings-search.ts` on the same flag.
 */

import { Globe, KeyRound, Plus, ShieldCheck, Trash2 } from '@/lib/icons';
import { useId, useRef, useState, type FormEvent } from 'react';
import { toast } from 'sonner';

import { SettingsSection } from '@/components/settings/SettingsSection';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { Input } from '@/components/ui/input';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { RetryButton } from '@/components/ui/retry-button';
import { RowActions } from '@/components/ui/row-actions';
import { Switch } from '@/components/ui/switch';
import { useConfirm } from '@/components/ui/use-confirm';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { capabilityMounted } from '@/lib/capability-availability';
import { useSandboxEgress, type AddGrantResult } from '@/hooks/useSandboxEgress';
import { CONNECTOR_LABELS, isValidConnectorType } from '@/constants/connectors';
import { useTranslation } from '@/i18n/client';
import { formatInstant } from '@/lib/format-instant';
import { haptic } from '@/lib/haptics';
import type { Language } from '@/i18n/settings';
import type { EgressGrant, ReachableHost } from '@/types/sandbox-egress';
import type { BaseSettingsProps } from '@/types/settings';

/** A count that holds something reads tinted; an empty one keeps the neutral pill. */
function countTone(count: number): string | undefined {
  return count > 0 ? 'bg-primary/10 text-primary' : undefined;
}

/** The brand name of a connector (`CONNECTOR_LABELS`), or its raw key for one the constants do not know. */
function connectorLabel(connector: string | null): string {
  if (connector && isValidConnectorType(connector)) return CONNECTOR_LABELS[connector];
  return connector ?? '';
}

export function SandboxEgressSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  // The grants are a RECORD: the person reads and withdraws them under the
  // deployment flag, whatever the operator's switch says.
  const flagOn = capabilityMounted(config, 'python_sandbox_egress');
  const egress = useSandboxEgress(flagOn);

  if (!flagOn || egress.unavailable) return null;

  return (
    <SettingsSection
      value="sandbox-egress"
      title={t('settings.sandbox_egress.title')}
      description={t('settings.sandbox_egress.description')}
      icon={Globe}
    >
      {egress.loadError ? (
        <div className="flex items-center gap-3">
          <p className="text-sm text-muted-foreground">{t('common.error')}</p>
          {/* Room on the right for the spinner its read shows. */}
          <RetryButton
            variant="link"
            className="h-auto p-0 pr-3"
            busy={egress.loading || egress.refreshing}
            onRetry={egress.refetch}
          >
            {t('common.retry')}
          </RetryButton>
        </div>
      ) : (
        <div className="space-y-3">
          {egress.askEnabled === false && (
            <p className="text-xs text-muted-foreground">
              {t('settings.sandbox_egress.ask_disabled')}
            </p>
          )}
          <Disclosure
            surface="nested"
            icon={ShieldCheck}
            title={t('settings.sandbox_egress.reachable_title')}
            description={t('settings.sandbox_egress.reachable_description')}
            badge={egress.reachable.length}
            badgeClassName={countTone(egress.reachable.length)}
          >
            <ReachableList hosts={egress.reachable} lng={lng} />
          </Disclosure>
          {/* An instance that never asks can hold no NEW permission: the block is
              drawn only for what was granted before it stopped asking (ADR-280:
              a switch removes the capability, never the record). */}
          {(egress.askEnabled !== false || egress.grants.length > 0) && (
            <Disclosure
              surface="nested"
              icon={Globe}
              title={t('settings.sandbox_egress.grants_title')}
              description={t('settings.sandbox_egress.grants_description')}
              badge={egress.total}
              badgeClassName={countTone(egress.total)}
            >
              <div className="space-y-5">
                <GrantList
                  grants={egress.grants}
                  total={egress.total}
                  maxPerUser={egress.maxPerUser}
                  lng={lng}
                  setScope={egress.setScope}
                  revoke={egress.revoke}
                  revokeAll={egress.revokeAll}
                />
                {egress.askEnabled === true && <AddHostForm lng={lng} add={egress.add} />}
              </div>
            </Disclosure>
          )}
        </div>
      )}
    </SettingsSection>
  );
}

/** The fold's body: its title and description belong to the `Disclosure`. */
function ReachableList({ hosts, lng }: { hosts: ReachableHost[]; lng: Language }) {
  const { t } = useTranslation(lng);
  return (
    <div>
      {hosts.length === 0 ? (
        <p className="text-sm italic text-muted-foreground">
          {t('settings.sandbox_egress.reachable_empty')}
        </p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border bg-card">
          {hosts.map(host => (
            <li key={host.host} className="flex items-center gap-3 px-3 py-2">
              {host.status === 'connector' ? (
                <KeyRound className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
              ) : (
                <Globe className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
              )}
              <div className="min-w-0 flex-1">
                <p className="truncate font-mono text-sm">{host.host}</p>
                <p className="text-xs text-muted-foreground">
                  {host.status === 'connector'
                    ? t('settings.sandbox_egress.source_connector', {
                        connector: connectorLabel(host.connector),
                      })
                    : t('settings.sandbox_egress.source_operator')}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function GrantList({
  grants,
  total,
  maxPerUser,
  lng,
  setScope,
  revoke,
  revokeAll,
}: {
  grants: EgressGrant[];
  total: number;
  maxPerUser: number;
  lng: Language;
  setScope: (id: string, shareTurnData: boolean) => Promise<boolean>;
  revoke: (id: string) => Promise<boolean>;
  revokeAll: () => Promise<number | null>;
}) {
  const { t } = useTranslation(lng);
  const [busyId, setBusyId] = useState<string | null>(null);
  const notShown = Math.max(0, total - grants.length);

  const handleScope = async (grant: EgressGrant, shareTurnData: boolean) => {
    setBusyId(grant.id);
    const ok = await setScope(grant.id, shareTurnData);
    setBusyId(null);
    if (ok) haptic('confirm');
    else toast.error(t('common.error'));
  };

  const handleRevoke = async (grant: EgressGrant) => {
    setBusyId(grant.id);
    const ok = await revoke(grant.id);
    setBusyId(null);
    if (ok) {
      haptic('confirm');
      toast.success(t('settings.sandbox_egress.revoked', { host: grant.host }));
    } else toast.error(t('common.error'));
  };

  // The fold's body: its title and description belong to the `Disclosure`.
  return (
    <div>
      {total > 0 && <RevokeAllButton lng={lng} total={total} revokeAll={revokeAll} />}
      {grants.length === 0 ? (
        <p className="text-sm italic text-muted-foreground">
          {t('settings.sandbox_egress.grants_empty')}
        </p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border bg-card">
          {grants.map(grant => (
            <GrantRow
              key={grant.id}
              grant={grant}
              lng={lng}
              busy={busyId === grant.id}
              onScope={share => handleScope(grant, share)}
              onRevoke={() => handleRevoke(grant)}
            />
          ))}
        </ul>
      )}
      {notShown > 0 && (
        <p className="mt-2 text-xs text-muted-foreground">
          {t('settings.sandbox_egress.grants_not_shown', { count: notShown })}
        </p>
      )}
      {maxPerUser > 0 && (
        <Capacity
          held={total}
          max={maxPerUser}
          label={t('settings.sandbox_egress.capacity_label')}
          text={t('settings.sandbox_egress.capacity', { held: total, max: maxPerUser })}
        />
      )}
    </div>
  );
}

/**
 * « Revoke all » (owner request 2026-12-18): bulk destruction, solid red (ADR-207), asked
 * first with how many hosts the next runs will ask about again. Shown once the server did
 * it, with its exact count; the button leaves with the grants and hands the keyboard on.
 */
function RevokeAllButton({
  lng,
  total,
  revokeAll,
}: {
  lng: Language;
  total: number;
  revokeAll: () => Promise<number | null>;
}) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const [busy, setBusy] = useState(false);
  const own = useRef<HTMLButtonElement>(null);
  useHandOnLeave(own);

  const handleRevokeAll = async () => {
    if (busy) return;
    const confirmed = await confirm({
      title: t('settings.sandbox_egress.revoke_all_title'),
      description: t('settings.sandbox_egress.revoke_all_description', { count: total }),
      confirmLabel: t('settings.sandbox_egress.revoke_all_confirm'),
      destructive: true,
    });
    if (!confirmed) return;
    setBusy(true);
    let revoked: number | null;
    try {
      revoked = await revokeAll();
    } finally {
      setBusy(false);
    }
    if (revoked === null) {
      toast.error(t('common.error'));
      return;
    }
    haptic('confirm');
    toast.success(t('settings.sandbox_egress.revoked_all', { count: revoked }));
  };

  return (
    <div className="mb-2 flex justify-end">
      <Button
        ref={own}
        variant="destructive"
        size="sm"
        isLoading={busy}
        aria-disabled={busy || undefined}
        onClick={() => void handleRevokeAll()}
      >
        <Trash2 aria-hidden="true" />
        {t('settings.sandbox_egress.revoke_all')}
      </Button>
      {confirmDialog}
    </div>
  );
}

function GrantRow({
  grant,
  lng,
  busy,
  onScope,
  onRevoke,
}: {
  grant: EgressGrant;
  lng: Language;
  busy: boolean;
  onScope: (shareTurnData: boolean) => void;
  onRevoke: () => void;
}) {
  const { t } = useTranslation(lng);
  const switchId = `egress-scope-${grant.id}`;
  return (
    <li className="flex flex-col gap-2 px-3 py-2 sm:flex-row sm:items-center sm:gap-3">
      <div className="min-w-0 flex-1">
        <p className="truncate font-mono text-sm">{grant.host}</p>
        <p className="text-xs text-muted-foreground">
          {t('settings.sandbox_egress.granted_on', {
            date: formatInstant(grant.created_at, lng, 'short'),
          })}
          {' · '}
          {grant.last_used_at
            ? t('settings.sandbox_egress.last_used', {
                date: formatInstant(grant.last_used_at, lng, 'short'),
              })
            : t('settings.sandbox_egress.never_used')}
        </p>
      </div>
      <div className="flex items-center justify-between gap-3 sm:justify-end">
        <label htmlFor={switchId} className="flex items-center gap-2 text-xs">
          <Switch
            id={switchId}
            checked={grant.share_turn_data}
            onCheckedChange={checked => onScope(checked)}
            aria-disabled={busy || undefined}
          />
          <span>{t('settings.sandbox_egress.with_data')}</span>
        </label>
        <RowActions
          menuLabel={t('settings.sandbox_egress.row_menu', { host: grant.host })}
          actions={[
            {
              key: 'revoke',
              label: t('settings.sandbox_egress.revoke', { host: grant.host }),
              icon: Trash2,
              tone: 'destructive',
              loading: busy,
              onSelect: onRevoke,
            },
          ]}
        />
      </div>
    </li>
  );
}

/**
 * Allow a host by hand: where no question can be asked (a turn in Pipeline
 * mode, a routine), a run reaches only what is listed here. The server
 * normalises the name and names a refusal, drawn beside the field.
 */
function AddHostForm({
  lng,
  add,
}: {
  lng: Language;
  add: (host: string, shareTurnData: boolean) => Promise<AddGrantResult>;
}) {
  const { t } = useTranslation(lng);
  const [host, setHost] = useState('');
  const [share, setShare] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fieldId = useId();
  const hintId = `${fieldId}-hint`;
  const errorId = `${fieldId}-error`;
  const scopeId = `${fieldId}-scope`;
  const typed = host.trim();
  const blocked = busy || typed === '';

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (blocked) return;
    setBusy(true);
    let outcome: AddGrantResult;
    try {
      outcome = await add(typed, share);
    } finally {
      setBusy(false);
    }
    if (outcome.ok) {
      haptic('confirm');
      toast.success(t('settings.sandbox_egress.added', { host: outcome.host }));
      setHost('');
      setShare(false);
      setError(null);
      return;
    }
    setError(
      outcome.code ? t(`settings.sandbox_egress.add_errors.${outcome.code}`) : t('common.error')
    );
  };

  return (
    <form onSubmit={event => void handleSubmit(event)} noValidate>
      <h4 className="flex items-center gap-2 text-sm font-semibold">
        <Plus className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {t('settings.sandbox_egress.add_title')}
      </h4>
      <p id={hintId} className="mt-1 text-xs text-muted-foreground">
        {t('settings.sandbox_egress.add_description')}
      </p>
      <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-center">
        <Input
          id={fieldId}
          type="text"
          inputMode="url"
          autoCapitalize="none"
          autoCorrect="off"
          autoComplete="off"
          spellCheck={false}
          className="min-w-0 flex-1 font-mono"
          value={host}
          placeholder={t('settings.sandbox_egress.add_placeholder')}
          aria-label={t('settings.sandbox_egress.add_label')}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${hintId} ${errorId}` : hintId}
          onChange={event => {
            setHost(event.target.value);
            setError(null);
          }}
        />
        <Button type="submit" size="sm" aria-disabled={blocked || undefined}>
          {busy ? (
            <LoadingSpinner className="mr-2 h-4 w-4" />
          ) : (
            <Plus className="mr-2 h-4 w-4" aria-hidden="true" />
          )}
          {t('settings.sandbox_egress.add_submit')}
        </Button>
      </div>
      <label htmlFor={scopeId} className="mt-2 flex items-center gap-2 text-xs">
        <Switch id={scopeId} checked={share} onCheckedChange={setShare} />
        <span>{t('settings.sandbox_egress.add_scope')}</span>
      </label>
      {error && (
        <p id={errorId} role="alert" className="mt-2 text-xs text-destructive">
          {error}
        </p>
      )}
    </form>
  );
}

/** What the account holds against the cap the instance enforces. */
function Capacity({
  held,
  max,
  label,
  text,
}: {
  held: number;
  max: number;
  label: string;
  text: string;
}) {
  const pct = Math.min(100, Math.round((held / max) * 100));
  return (
    <div className="mt-3">
      <div className="flex items-center justify-between gap-3 text-xs">
        <span className="font-medium">{label}</span>
        <span className="tabular-nums text-muted-foreground">{text}</span>
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuenow={held}
        aria-valuemin={0}
        aria-valuemax={max}
        className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-muted"
      >
        <div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
