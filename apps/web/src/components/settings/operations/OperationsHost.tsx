'use client';

/**
 * One host of the Operations screen (ADR-408).
 *
 * The card reads the host's own account of itself — its kit, its CLI, whether
 * its rules are proven for this kit on this CLI — and says, when the host could
 * not be read, WHY (the server's sentence, in the reader's language). Two acts
 * start something on the host: its self-test, and an update of its CLI. Each of
 * their outcomes is said for what it is: « still running » and « not known
 * yet » are neither a success nor a failure, and an act that brought no answer
 * of the host's says whether anything came back at all — never a guessed cause —
 * before the host and the journal are read again: they say what it came to.
 *
 * The policy the host enforces — what runs without asking, what no confirmation
 * lifts — is the host's, read with the rest and folded: an administrator
 * consults it, they do not scan it.
 */

import { useRef, useState, type ReactNode } from 'react';
import { toast } from 'sonner';

import { FailedChecks } from '@/components/settings/operations/FailedChecks';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useConfirm } from '@/components/ui/use-confirm';
import { useOperationsActs, useOperationsHost, type HostActMiss } from '@/hooks/useAdminOperations';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { usePressedButton, type PressedButtonProps } from '@/hooks/usePressedButton';
import { languageOf, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate } from '@/lib/format';
import { ListChecks, RefreshCw, ShieldAlert } from '@/lib/icons';
import {
  hostHealth,
  hostHealthTone,
  offMeasuredVersion,
  type CliUpdateResult,
  type HostStatus,
  type OperationsServer,
  type SelfTestRecord,
} from '@/lib/operations';

const KEYS = 'settings.admin.operations.hosts';

/** An instant as an administrator reads it: day and time, in their zone. */
const DATE_TIME: Intl.DateTimeFormatOptions = { dateStyle: 'short', timeStyle: 'short' };

type HostAct = 'selftest' | 'update' | 'measured';

/** An act that brought no answer of the host's, as it is said. */
const MISS_KEYS: Readonly<Record<HostActMiss['miss'], string>> = {
  no_answer: `${KEYS}.act_no_answer`,
  error: `${KEYS}.act_error`,
};

interface Reading {
  t: TextTranslator;
  lng: Language;
  readerZone: string;
}

function Fact({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
      <dt className="text-xs text-muted-foreground">{term}</dt>
      <dd className="min-w-0 text-sm [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/** What the last self-test says, or that the host owes one. */
function SelfTestLine({
  host,
  reading: { t, lng, readerZone },
}: {
  host: HostStatus;
  reading: Reading;
}) {
  const health = hostHealth(host);
  const record: SelfTestRecord | null = host.selftest;
  const when =
    record?.at != null
      ? formatDate(record.at, languageOf(lng), { ...DATE_TIME, timeZone: readerZone })
      : null;
  if (health === 'ready') {
    return when === null ? null : (
      <p className="text-xs text-muted-foreground">{t(`${KEYS}.selftest_at`, { date: when })}</p>
    );
  }
  if (health === 'selftest_owed') {
    return <p className="text-sm text-muted-foreground">{t(`${KEYS}.owed_hint`)}</p>;
  }
  return (
    <div className="space-y-1.5">
      <p className="text-sm text-destructive">{t(`${KEYS}.failed_hint`)}</p>
      {when !== null && (
        <p className="text-xs text-muted-foreground">
          {t(`${KEYS}.selftest_failed_at`, { date: when })}
        </p>
      )}
      {record?.reason != null && <p className="text-sm">{record.reason}</p>}
      <FailedChecks checks={record?.checks ?? {}} t={t} />
      {record !== null && record.not_attempted.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {t(`${KEYS}.not_attempted`, { commands: record.not_attempted.join(', ') })}
        </p>
      )}
    </div>
  );
}

/**
 * The policy the host enforces, folded: consulted, never scanned. The host's
 * card stands on the page's ground, so its folds take the card's (grounds
 * alternate at every level).
 */
function Policy({ host, t }: { host: HostStatus; t: TextTranslator }) {
  if (host.read_rules.length === 0 && host.hard_rules.length === 0) return null;
  return (
    <div className="space-y-2">
      <Disclosure
        icon={ListChecks}
        title={t(`${KEYS}.policy.reads`)}
        description={t(`${KEYS}.policy.reads_description`)}
        badge={host.read_rules.length}
      >
        <ul className="space-y-1">
          {host.read_rules.map(rule => (
            <li key={rule} className="font-mono text-xs [overflow-wrap:anywhere]">
              {rule}
            </li>
          ))}
        </ul>
      </Disclosure>
      <Disclosure
        icon={ShieldAlert}
        title={t(`${KEYS}.policy.hard`)}
        description={t(`${KEYS}.policy.hard_description`)}
        badge={host.hard_rules.length}
      >
        <ul className="space-y-2">
          {host.hard_rules.map(rule => (
            <li key={rule.rule} className="space-y-0.5">
              <p className="font-mono text-xs [overflow-wrap:anywhere]">{rule.rule}</p>
              <p className="text-sm">{rule.reason}</p>
            </li>
          ))}
        </ul>
      </Disclosure>
    </div>
  );
}

/**
 * Installs the version the kit was measured on — offered only while the host
 * runs another. Done, it leaves with that difference while it holds the
 * keyboard the person pressed it with: the card keeps it.
 */
function InstallMeasured({
  press,
  children,
}: {
  /** What `usePressedButton` gives the button of this act. */
  press: PressedButtonProps;
  children: string;
}) {
  const button = useRef<HTMLButtonElement>(null);
  useHandOnLeave(button);
  return (
    <Button ref={button} type="button" variant="outline" size="sm" {...press}>
      {children}
    </Button>
  );
}

/** A host that was read: its facts, its acts, its policy. */
function HostRead({
  server,
  host,
  waitSeconds,
  reading,
  onReadAgain,
  onActed,
}: {
  server: OperationsServer;
  host: HostStatus;
  waitSeconds: number;
  reading: Reading;
  onReadAgain: () => Promise<void>;
  onActed: () => void;
}) {
  const { t } = reading;
  const { runSelfTest, updateCli } = useOperationsActs();
  const { confirm, confirmDialog } = useConfirm();
  const [acting, setActing] = useState(false);
  const [lastUpdate, setLastUpdate] = useState<CliUpdateResult | null>(null);
  const press = usePressedButton<HostAct>(acting);
  const name = server.name;

  const settled = async () => {
    await onReadAgain();
    onActed();
  };

  const selfTest = async () => {
    setActing(true);
    const result = await runSelfTest(name, waitSeconds);
    setActing(false);
    if ('miss' in result) toast.error(t(MISS_KEYS[result.miss], { name }));
    else if (result.state === 'passed') toast.success(t(`${KEYS}.selftest.passed`, { name }));
    else if (result.state === 'pending') toast.info(t(`${KEYS}.selftest.pending`, { name }));
    else
      toast.error(t(`${KEYS}.selftest.failed`, { name }), {
        description: result.reason ?? undefined,
      });
    await settled();
  };

  const say = (result: CliUpdateResult) => {
    if (result.state === 'unknown') {
      toast.info(t(`${KEYS}.update.unknown`, { name }));
    } else if (result.state !== 'updated') {
      toast.error(t(`${KEYS}.update.failed`, { name }), {
        description: result.reason ?? undefined,
      });
    } else if (result.before !== null && result.before === result.after) {
      toast.success(t(`${KEYS}.update.unchanged`, { name, version: result.after }));
    } else {
      toast.success(
        t(`${KEYS}.update.updated`, { name, before: result.before, after: result.after })
      );
    }
  };

  const update = async (version: string | null) => {
    const agreed = await confirm({
      title: t(`${KEYS}.update.confirm_title`, { name }),
      description:
        version === null
          ? t(`${KEYS}.update.confirm_description`)
          : t(`${KEYS}.update.confirm_description_version`, { version }),
      confirmLabel: t(`${KEYS}.update.confirm`),
      destructive: false,
    });
    if (!agreed) return;
    setActing(true);
    const result = await updateCli(name, version, waitSeconds);
    setActing(false);
    if ('miss' in result) {
      toast.error(t(MISS_KEYS[result.miss], { name }));
    } else {
      setLastUpdate(result);
      say(result);
    }
    await settled();
  };

  const unreadable = host.error_code !== null;
  const measured = host.pinned_cli_version;

  return (
    <div className="space-y-3">
      {unreadable ? (
        <p className="text-sm text-destructive">{host.reason ?? t(`${KEYS}.unreadable`)}</p>
      ) : (
        <>
          <dl className="space-y-1">
            <Fact term={t(`${KEYS}.kit`)}>
              <span className="font-mono">{host.kit ?? '—'}</span>
            </Fact>
            <Fact term={t(`${KEYS}.cli`)}>
              {/* No version stated: absent, or present and no longer starting (an
                  update can leave it so) — « not installed » would be a guess. */}
              <span className="font-mono">
                {host.cli_version ?? t(`${KEYS}.cli_not_answering`)}
              </span>
              {offMeasuredVersion(host) && measured !== null && (
                <span className="ml-2 text-xs text-muted-foreground">
                  {t(`${KEYS}.cli_measured`, { version: measured })}
                </span>
              )}
            </Fact>
          </dl>
          <SelfTestLine host={host} reading={reading} />
        </>
      )}
      {lastUpdate !== null && lastUpdate.detail !== '' && (
        <Disclosure title={t(`${KEYS}.update.detail`)}>
          <pre className="whitespace-pre-wrap font-mono text-xs [overflow-wrap:anywhere]">
            {lastUpdate.detail}
          </pre>
        </Disclosure>
      )}
      {!unreadable && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" size="sm" {...press('selftest', selfTest)}>
            {t(`${KEYS}.run_selftest`)}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            {...press('update', () => update(null))}
          >
            {t(`${KEYS}.update_cli`)}
          </Button>
          {offMeasuredVersion(host) && measured !== null && (
            <InstallMeasured press={press('measured', () => update(measured))}>
              {t(`${KEYS}.install_measured`, { version: measured })}
            </InstallMeasured>
          )}
        </div>
      )}
      {!unreadable && <Policy host={host} t={t} />}
      {confirmDialog}
    </div>
  );
}

export function OperationsHost({
  server,
  waitSeconds,
  t,
  lng,
  readerZone,
  onActed,
}: {
  server: OperationsServer;
  /** How long the API may take for an act on a host (`host_act_wait_seconds`). */
  waitSeconds: number;
  t: TextTranslator;
  lng: Language;
  readerZone: string;
  /** An act of this card may have added a run: whoever lists the runs reads them again. */
  onActed: () => void;
}) {
  const query = useOperationsHost(server.name);
  const host = query.data;
  const health = host === undefined ? null : hostHealth(host);

  let body: ReactNode;
  if (host !== undefined) {
    body = (
      <HostRead
        server={server}
        host={host}
        waitSeconds={waitSeconds}
        reading={{ t, lng, readerZone }}
        onReadAgain={query.refetch}
        onActed={onActed}
      />
    );
  } else if (query.error) {
    body = (
      <div className="space-y-2">
        <p className="text-sm text-muted-foreground">{t(`${KEYS}.unreadable`)}</p>
        <RetryButton size="sm" busy={query.refreshing} onRetry={() => void query.refetch()}>
          {t('common.retry')}
        </RetryButton>
      </div>
    );
  } else {
    body = <Skeleton className="h-16 w-full rounded-lg" label={t(`${KEYS}.loading`)} />;
  }

  return (
    <li
      className="space-y-3 rounded-lg border border-border bg-background p-3"
      aria-busy={query.refreshing || undefined}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 space-y-0.5 [overflow-wrap:anywhere]">
          <p className="font-mono text-sm font-medium">{server.name}</p>
          {server.description !== '' && (
            <p className="text-xs text-muted-foreground">{server.description}</p>
          )}
        </div>
        {host !== undefined && health !== null && (
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant={hostHealthTone(health)}>{t(`${KEYS}.state.${health}`)}</Badge>
            {host.busy && <Badge variant="info">{t(`${KEYS}.state.busy`)}</Badge>}
            {/* Beside the state it refreshes, at every width: never a control alone on a row.
                Busy while the host is read again — after a press, or after an act. */}
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label={t(`${KEYS}.refresh_aria`, { name: server.name })}
              isLoading={query.refreshing}
              onClick={() => void query.refetch()}
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        )}
      </div>
      {body}
    </li>
  );
}
