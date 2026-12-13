'use client';

/**
 * Operations (ADR-408): the Claude CLI as the administrator's hands on a host.
 *
 * From the chat, an administrator asks LIA to inspect a host or to act on it;
 * this section is where what that needs is set and read: the credential the
 * CLI signs in with, each declared host's own account of itself, and the
 * journal of what was run.
 *
 * The overview asks no host: it says what is declared and set, what is wrong
 * with the declaration (a code and the names of the fields at fault — never an
 * address), and what waits. A deployment with operations switched off has no
 * such routes: that is said as it is, never drawn as a failure.
 */

import { useState, type ReactNode } from 'react';

import { OperationsCredential } from '@/components/settings/operations/OperationsCredential';
import { OperationsHost } from '@/components/settings/operations/OperationsHost';
import { OperationsJournal } from '@/components/settings/operations/OperationsJournal';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { Badge } from '@/components/ui/badge';
import { FormSection } from '@/components/ui/form-section';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useOperationsOverview } from '@/hooks/useAdminOperations';
import { useAuth } from '@/hooks/useAuth';
import { useTranslation } from '@/i18n/client';
import { languageOf, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { accountTimezone } from '@/lib/account-timezone';
import { Server, Wrench } from '@/lib/icons';
import { runDuration, type OperationsOverview, type OperationsWaiting } from '@/lib/operations';
import type { BaseSettingsProps } from '@/types/settings';

const KEYS = 'settings.admin.operations';

/** What waits in the journal — said only when something does. */
function Waiting({
  waiting,
  t,
  lng,
}: {
  waiting: OperationsWaiting;
  t: TextTranslator;
  lng: Language;
}) {
  if (waiting.open === 0 && waiting.untold === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {waiting.open > 0 && (
        <Badge variant="info">{t(`${KEYS}.waiting.open`, { count: waiting.open })}</Badge>
      )}
      {waiting.open > 0 && (
        <span className="text-xs text-muted-foreground tabular-nums">
          {t(`${KEYS}.waiting.oldest`, {
            duration: runDuration(waiting.oldest_open_seconds * 1000, lng),
          })}
        </span>
      )}
      {waiting.untold > 0 && (
        <Badge variant="warning">{t(`${KEYS}.waiting.untold`, { count: waiting.untold })}</Badge>
      )}
    </div>
  );
}

/** The declared hosts — or why none can be reached, or how to declare one. */
function Hosts({
  overview,
  t,
  lng,
  readerZone,
  onActed,
}: {
  overview: OperationsOverview;
  t: TextTranslator;
  lng: Language;
  readerZone: string;
  onActed: () => void;
}) {
  let body: ReactNode;
  if (overview.declaration_defect !== null) {
    body = (
      <InfoBox variant="warning">
        <p className="text-sm">
          {t(`${KEYS}.declaration.defects.${overview.declaration_defect}`, {
            defaultValue: overview.declaration_defect,
          })}
        </p>
        {overview.defect_fields.length > 0 && (
          <p className="mt-1 text-xs">
            {t(`${KEYS}.declaration.fields`, { fields: overview.defect_fields.join(', ') })}
          </p>
        )}
      </InfoBox>
    );
  } else if (overview.servers.length === 0) {
    body = <p className="text-sm text-muted-foreground">{t(`${KEYS}.hosts.none`)}</p>;
  } else {
    body = (
      <ul className="space-y-2" aria-label={t(`${KEYS}.hosts.title`)}>
        {overview.servers.map(server => (
          <OperationsHost
            key={server.name}
            server={server}
            waitSeconds={overview.host_act_wait_seconds}
            t={t}
            lng={lng}
            readerZone={readerZone}
            onActed={onActed}
          />
        ))}
      </ul>
    );
  }
  return (
    <FormSection icon={Server} title={t(`${KEYS}.hosts.title`)}>
      {body}
    </FormSection>
  );
}

export default function AdminOperationsSection({ lng }: BaseSettingsProps) {
  const { t } = useTranslation(lng, 'translation');
  const { user } = useAuth();
  const read = useOperationsOverview();
  // Bumped when an act may have added or closed a run: the journal reads its page again.
  const [revision, setRevision] = useState(0);
  const language = languageOf(lng);
  const readerZone = accountTimezone(user);
  const { overview, refetch } = read;

  const runsChanged = () => {
    setRevision(current => current + 1);
    void refetch();
  };

  let body: ReactNode;
  if (read.off) {
    body = <InfoBox className="text-sm">{t(`${KEYS}.off`)}</InfoBox>;
  } else if (overview === undefined && read.failed) {
    body = (
      <div className="space-y-2">
        <p className="text-sm text-muted-foreground">{t(`${KEYS}.load_error`)}</p>
        <RetryButton size="sm" busy={read.refreshing} onRetry={() => void refetch()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else if (overview === undefined) {
    body = (
      <>
        <LoadingAnnouncement />
        <div className="space-y-2">
          {[0, 1, 2].map(index => (
            <Skeleton key={index} className="h-16 w-full rounded-lg" />
          ))}
        </div>
      </>
    );
  } else {
    body = (
      <div className="space-y-6" aria-busy={read.refreshing || undefined}>
        <div className="space-y-3">
          {/* The section's own size: an explanation never outweighs what it explains,
              least of all on a phone, where it comes before the content. */}
          <InfoBox className="text-sm text-muted-foreground">{t(`${KEYS}.intro`)}</InfoBox>
          {/* A refresh that failed keeps what was read on screen, and says it failed. */}
          {read.failed && <InfoBox variant="warning">{t(`${KEYS}.load_error`)}</InfoBox>}
          <Waiting waiting={overview.waiting} t={t} lng={language} />
        </div>
        <OperationsCredential
          credential={overview.credential}
          rule={overview.credential_rule}
          t={t}
          lng={language}
          readerZone={readerZone}
          onChanged={() => void refetch()}
        />
        <Hosts
          overview={overview}
          t={t}
          lng={language}
          readerZone={readerZone}
          onActed={runsChanged}
        />
        <OperationsJournal
          t={t}
          lng={language}
          readerZone={readerZone}
          revision={revision}
          onClosed={runsChanged}
        />
      </div>
    );
  }

  return (
    <SettingsSection
      value="admin-operations"
      // Literal keys: the settings search names this section by the same two
      // (`settings-search.ts`), and a guard holds the two sides to each other.
      title={t('settings.admin.operations.title')}
      description={t('settings.admin.operations.description')}
      icon={Wrench}
    >
      {body}
    </SettingsSection>
  );
}
