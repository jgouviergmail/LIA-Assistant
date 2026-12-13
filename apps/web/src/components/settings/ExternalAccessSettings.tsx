'use client';

/**
 * Settings › External access (spec 2026-11-29, Part 1): the person's own devices — an iPhone
 * Shortcut started by Siri, an ESP32, a web server — talk to LIA in plain text with a personal
 * key.
 *
 * The section holds the person's switch, the one address a device calls (the server's own,
 * never rebuilt here), the secret of a key just made (shown once), the keys, and the form that
 * makes one. With the operator's capability closed (its door, `capabilityAvailable`), the keys
 * stay listed and revocable and none is added or widened (ADR-280). Creating, rotating and
 * changing a level ask for a recent re-authentication.
 */

import Link from 'next/link';
import { toast } from 'sonner';

import { StepUpDialog } from '@/components/auth/StepUpDialog';
import { IngestionApiPanel } from '@/components/ingestion/IngestionApiPanel';
import { ExternalAccessKeyForm } from '@/components/settings/ExternalAccessKeyForm';
import { ExternalAccessKeyRow } from '@/components/settings/ExternalAccessKeyRow';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useExternalAccess, type ExternalAccessState } from '@/hooks/useExternalAccess';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { capabilityAvailable } from '@/lib/capability-availability';
import { BookOpen, KeyRound, Plus, Smartphone } from '@/lib/icons';
import type { BaseSettingsProps } from '@/types/settings';
import type { ExternalAccessView } from '@/types/external-access';

export const EXTERNAL_ACCESS_SECTION = 'settings.external_access';
const S = EXTERNAL_ACCESS_SECTION;
const SWITCH_ID = 'external-access-switch';

/** What every part of the section is drawn from. */
interface PartProps {
  lng: Language;
  view: ExternalAccessView;
  state: ExternalAccessState;
  /** The operator's door: closed, nothing is added or widened, the keys stay. */
  actsOpen: boolean;
}

function PersonSwitch({ lng, view, state, actsOpen }: PartProps) {
  const { t } = useTranslation(lng);
  if (!actsOpen) {
    return <p className="text-sm text-muted-foreground">{t(`${S}.capability_closed`)}</p>;
  }
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="min-w-0 space-y-0.5">
        <label htmlFor={SWITCH_ID} className="block text-sm font-medium text-foreground">
          {t(`${S}.switch_label`)}
        </label>
        <p className="text-sm text-muted-foreground">{t(`${S}.switch_description`)}</p>
      </div>
      <Switch
        id={SWITCH_ID}
        checked={view.enabled}
        busy={state.acting}
        onCheckedChange={async checked => {
          const result = await state.setEnabled(checked);
          if (!result.done) toast.error(t(`${S}.errors.generic`));
        }}
      />
    </div>
  );
}

function AddressAndSecret({ lng, view, state }: Omit<PartProps, 'actsOpen'>) {
  const { t } = useTranslation(lng);
  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      toast.success(t(`${S}.copied`));
    } catch {
      toast.error(t('common.copyFailed'));
    }
  }
  return (
    <>
      {/* The secret appears once: said to a screen reader as it arrives (spec §11.1). */}
      <p role="status" className="sr-only">
        {state.secret ? t(`${S}.secret_label`) : ''}
      </p>
      <IngestionApiPanel
        endpoints={[
          {
            id: 'external-access-url',
            label: t(`${S}.address_label`),
            url: view.rest_url,
            hint: t(`${S}.address_hint`),
          },
        ]}
        labels={{
          copy: t('common.copy'),
          close: t('common.close'),
          show: t('common.show'),
          hide: t('common.hide'),
          secret: t(`${S}.secret_label`),
        }}
        secret={state.secret}
        onClearSecret={state.clearSecret}
        onCopy={value => void copy(value)}
      />
    </>
  );
}

function KeysList({ lng, view, state, actsOpen }: PartProps) {
  const { t } = useTranslation(lng);
  if (view.keys.length === 0) {
    return <p className="text-sm text-muted-foreground">{t(`${S}.keys_empty`)}</p>;
  }
  return (
    <ul className="divide-y divide-border" aria-label={t(`${S}.keys_title`)}>
      {view.keys.map(key => (
        <ExternalAccessKeyRow
          key={key.id}
          lng={lng}
          entry={key}
          state={state}
          editable={actsOpen}
          dispenses={view.full_dispenses}
        />
      ))}
    </ul>
  );
}

function ExternalAccessBody({ lng, view, state, actsOpen }: PartProps) {
  const { t } = useTranslation(lng);
  return (
    <div className="space-y-6" aria-busy={state.refreshing || undefined}>
      <PersonSwitch lng={lng} view={view} state={state} actsOpen={actsOpen} />
      <AddressAndSecret lng={lng} view={view} state={state} />
      <div className="space-y-2">
        <h4 className="flex items-center gap-2 text-sm font-medium text-foreground">
          <KeyRound className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
          {t(`${S}.keys_title`)}
        </h4>
        <KeysList lng={lng} view={view} state={state} actsOpen={actsOpen} />
      </div>
      {actsOpen && (
        <div className="space-y-2">
          <h4 className="flex items-center gap-2 text-sm font-medium text-foreground">
            <Plus className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            {t(`${S}.create_title`)}
          </h4>
          <ExternalAccessKeyForm lng={lng} state={state} dispenses={view.full_dispenses} />
        </div>
      )}
      <Link
        href={`/${lng}/dashboard/settings/external-access/guide`}
        className="inline-flex items-center gap-2 rounded-lg text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <BookOpen className="size-4" aria-hidden="true" />
        {t(`${S}.guide_link`)}
      </Link>
    </div>
  );
}

export function ExternalAccessSettings({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng);
  const { config } = useAppConfig();
  const actsOpen = capabilityAvailable(config, 'external_access');
  const state = useExternalAccess();
  let body;
  if (state.view) {
    body = <ExternalAccessBody lng={lng} view={state.view} state={state} actsOpen={actsOpen} />;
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
    body = <Skeleton className="h-40 w-full" label={t(`${S}.loading`)} />;
  }
  return (
    <SettingsSection
      value="external-access"
      title={t('settings.external_access.title')}
      description={t('settings.external_access.description')}
      icon={Smartphone}
    >
      {body}
      <StepUpDialog
        open={state.stepUp.open}
        onVerified={state.stepUp.onVerified}
        onCancel={state.stepUp.onCancel}
      />
    </SettingsSection>
  );
}
