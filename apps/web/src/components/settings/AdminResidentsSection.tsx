'use client';

/**
 * The accounts a model lives in, as an administrator follows them (spec 2026-12-22): where
 * each one stands, its sessions, what it spends — and the pause, the end of a pause and the
 * wake that act on its rhythm. An account is declared from the users' table, never here.
 *
 * A record: read wherever the deployment has such accounts, the operator's switch off
 * included, and it then says that no session starts. Nothing of the notebook, nothing of
 * what was said.
 */

import { useState, type ReactNode } from 'react';
import { toast } from 'sonner';

import { useNow } from '@/components/media/use-now';
import { PauseResidentDialog } from '@/components/settings/residents/PauseResidentDialog';
import {
  CLOCK_STEP_MS,
  RESIDENTS_KEYS,
  residentName,
  type ResidentReading,
} from '@/components/settings/residents/reading';
import { ResidentCard } from '@/components/settings/residents/ResidentCard';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/empty-state';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useAdminResidents, type ResidentActOutcome } from '@/hooks/useAdminResidents';
import { useAuth } from '@/hooks/useAuth';
import { useTranslation } from '@/i18n/client';
import { languageOf } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import { Bot, RefreshCw } from '@/lib/icons';
import { settingsSectionHref } from '@/lib/settings-sections';
import type { BaseSettingsProps } from '@/types/settings';
import type { ResidentAdminRow } from '@/types/residents';

const KEYS = RESIDENTS_KEYS;

/** The place of the cards while the first read is on its way. */
function ResidentsSkeleton() {
  return (
    <>
      <LoadingAnnouncement />
      <div className="space-y-2">
        {[0, 1].map(index => (
          <Skeleton key={index} className="h-48 w-full rounded-lg" />
        ))}
      </div>
    </>
  );
}

export default function AdminResidentsSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const { user } = useAuth();
  const { mounted, offered, residents, failed, refreshing, refetch, acting, pause, resume, wake } =
    useAdminResidents();
  const [pausing, setPausing] = useState<ResidentAdminRow | null>(null);
  const now = new Date(useNow(CLOCK_STEP_MS));

  // Without such accounts on the instance, the pane says that the section is absent.
  if (!mounted) return null;

  const reading: ResidentReading = {
    t,
    lng: languageOf(lng),
    readerZone: accountTimezone(user),
  };

  /** Says what an act came to; one that never left says nothing. */
  const tell = (outcome: ResidentActOutcome, said: string, resident: ResidentAdminRow) => {
    if (outcome === 'done') {
      toast.success(t(`${KEYS}.actions.${said}`, { name: residentName(resident) }));
    }
    if (outcome === 'unconfirmed') toast.error(t(`${KEYS}.failed`));
  };

  let body: ReactNode;
  if (residents === undefined && failed) {
    body = (
      <div className="flex flex-col items-center gap-2">
        <EmptyState icon={Bot} description={t(`${KEYS}.load_error`)} />
        <RetryButton size="sm" busy={refreshing} onRetry={() => void refetch()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else if (residents === undefined) {
    body = <ResidentsSkeleton />;
  } else if (residents.length === 0) {
    body = (
      <EmptyState
        icon={Bot}
        description={t(`${KEYS}.empty`)}
        action={{
          label: t(`${KEYS}.empty_action`),
          href: settingsSectionHref(lng, 'admin-users'),
        }}
      />
    );
  } else {
    body = (
      <ul className="space-y-2" aria-label={t(`${KEYS}.list_label`)}>
        {residents.map(resident => (
          <ResidentCard
            key={resident.user_id}
            resident={resident}
            reading={reading}
            offered={offered}
            now={now}
            acting={acting}
            onPause={setPausing}
            onResume={async held => tell(await resume(held.user_id), 'resumed', held)}
            onWake={async resting => tell(await wake(resting.user_id), 'woken', resting)}
          />
        ))}
      </ul>
    );
  }

  return (
    <SettingsSection
      value="admin-residents"
      title={t('settings.admin.residents.title')}
      description={t('settings.admin.residents.description')}
      icon={Bot}
    >
      <div className="space-y-3" aria-busy={refreshing || undefined}>
        {!offered && <InfoBox className="text-sm">{t(`${KEYS}.closed`)}</InfoBox>}
        {residents !== undefined && failed && (
          <InfoBox variant="warning" className="text-sm">
            {t(`${KEYS}.load_error`)}
          </InfoBox>
        )}
        {residents !== undefined && (
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground tabular-nums">
              {t(`${KEYS}.count`, { count: residents.length })}
            </p>
            <Button
              variant="outline"
              size="sm"
              isLoading={refreshing}
              onClick={() => void refetch()}
            >
              <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />
              {t('common.refresh')}
            </Button>
          </div>
        )}
        {body}
      </div>
      {pausing !== null && (
        <PauseResidentDialog
          resident={pausing}
          t={t}
          busy={acting !== null}
          onPause={async note => {
            const outcome = await pause(pausing.user_id, note);
            // One nobody confirmed is said in the question itself, which stays open.
            if (outcome === 'done') tell(outcome, 'paused', pausing);
            return outcome;
          }}
          onClose={() => setPausing(null)}
        />
      )}
    </SettingsSection>
  );
}
