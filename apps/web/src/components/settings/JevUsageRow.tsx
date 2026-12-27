'use client';

import type { ReactNode } from 'react';
import {
  Activity,
  CircleCheck,
  Gauge,
  Hourglass,
  SlidersHorizontal,
  type LucideIcon,
} from '@/lib/icons';
import { JevGateThresholds } from '@/components/settings/JevGateThresholds';
import { JevUsageStatisticsPanel } from '@/components/settings/JevUsageStatisticsPanel';
import { Badge } from '@/components/ui/badge';
import { Disclosure } from '@/components/ui/disclosure';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatEuro, formatNumber, formatPercent } from '@/lib/format';
import { usageState, type JevUsageState } from '@/lib/jev-families';
import { lifecycleTone } from '@/lib/status-tone';
import type {
  JevObservationWindow,
  JevUsage,
  JevUsageStatistics,
  JevUsageStatus,
} from '@/types/jev';

const PREFIX = 'settings.admin.jev';
/** The lifecycle word each state takes its tone from (`lib/status-tone.ts`). */
const STATE_LIFECYCLE: Record<JevUsageState, string> = {
  active: 'active',
  standby: 'paused',
  unready: 'degraded',
  off: 'disabled',
};

/**
 * What the window says of a usage, on one line: how often it was asked, how often its
 * answer was applied, what it cost. A usage that pays without ever concluding shows it.
 */
function UsageSummary({
  lng,
  id,
  observes,
  statistics,
  pending,
}: {
  lng: Language;
  id: string;
  /** The usage applies nothing: what « concluded » counts for it is an answer it kept. */
  observes: boolean;
  statistics: JevUsageStatistics | undefined;
  /** The first read of the statistics is on its way. */
  pending: boolean;
}) {
  const { t } = useTranslation(lng, 'translation');
  if (!statistics) {
    // Nothing to say once the read failed: the section says it once, above.
    return pending ? <Skeleton className="h-4 w-44 max-w-full" /> : null;
  }
  if (statistics.operations === 0) {
    return (
      <p id={id} className="text-xs text-muted-foreground">
        {t(`${PREFIX}.summary.none`)}
      </p>
    );
  }
  const share = observes ? 'observed' : 'concluded';
  return (
    <p
      id={id}
      className="flex flex-wrap gap-x-2 gap-y-0.5 text-xs tabular-nums text-muted-foreground"
    >
      <span>
        {t(`${PREFIX}.summary.operations`, {
          count: statistics.operations,
          formatted: formatNumber(statistics.operations, lng),
        })}
      </span>
      <span aria-hidden="true">·</span>
      <span className={statistics.concluded === 0 ? 'font-medium text-warning' : undefined}>
        {t(`${PREFIX}.summary.${share}`, {
          share: formatPercent(statistics.concluded / statistics.operations, lng),
        })}
      </span>
      <span aria-hidden="true">·</span>
      <span>{formatEuro(statistics.cost_eur, 4, lng)}</span>
    </p>
  );
}

/**
 * A provisional observation's counter (owner decision 2026-12-18): nothing observed yet,
 * the days and the searches so far, or « OK » once enough was observed to decide. Said in
 * words, the success tone only adding to them.
 */
function ObservationCounter({ lng, standing }: { lng: Language; standing: JevObservationWindow }) {
  const { t } = useTranslation(lng, 'translation');
  if (standing.ready) {
    return (
      <Badge variant={lifecycleTone('ready')} className="gap-1">
        <CircleCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        {t(`${PREFIX}.observation.ready`)}
      </Badge>
    );
  }
  return (
    <p className="flex items-center gap-1.5 text-xs tabular-nums text-muted-foreground">
      <Hourglass className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {standing.first_day === null
        ? t(`${PREFIX}.observation.none`)
        : t(`${PREFIX}.observation.progress`, {
            day: formatNumber(standing.days, lng),
            days: formatNumber(standing.required_days, lng),
            observed: formatNumber(standing.operations, lng),
            needed: formatNumber(standing.required_operations, lng),
          })}
    </p>
  );
}

/** A sub-block of the fold: ruled off what precedes it, titled with its theme icon. */
function DetailBlock({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="space-y-3 border-t border-border pt-4">
      <h4 className="flex items-center gap-2 text-sm font-medium">
        <Icon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {title}
      </h4>
      {children}
    </section>
  );
}

/**
 * One usage, as a row of its family: its name, its state and its switch always in
 * sight with what the window says of it; what it does, its thresholds and its
 * statistics behind ONE fold.
 *
 * The row is a group named by the usage, so its fold reads « Settings and statistics »
 * each time and the group is what tells seventeen of them apart.
 */
export function JevUsageRow({
  lng,
  item,
  busy,
  days,
  statistics,
  statisticsPending,
  onToggle,
  onMoveThresholds,
}: {
  lng: Language;
  item: JevUsageStatus;
  busy: boolean;
  /** The window the screen asked for, in whole UTC days. */
  days: number;
  /** Undefined while the first read is pending or after it failed. */
  statistics: JevUsageStatistics | undefined;
  statisticsPending: boolean;
  onToggle: (usage: JevUsage, enabled: boolean) => void;
  onMoveThresholds: (usage: JevUsage, values: Record<string, number>) => Promise<void>;
}) {
  const { t } = useTranslation(lng, 'translation');
  const id = `jev-${item.usage}`;
  const labelId = `${id}-label`;
  const summaryId = `${id}-summary`;
  const state = usageState(item);
  return (
    <li className="min-w-0 border-b border-border py-4 first:pt-3 last:border-b-0 last:pb-1">
      <div role="group" aria-labelledby={labelId} className="space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Label id={labelId} htmlFor={id} className="cursor-pointer text-sm font-medium">
                {t(item.label_key)}
              </Label>
              <Badge variant={lifecycleTone(STATE_LIFECYCLE[state])}>
                {t(`${PREFIX}.state.${state}`)}
              </Badge>
              {!item.qualified && (
                <Badge variant="warning">{t(`${PREFIX}.thresholds.outsideRecord`)}</Badge>
              )}
            </div>
            <UsageSummary
              lng={lng}
              id={summaryId}
              observes={item.observes}
              statistics={statistics}
              pending={statisticsPending}
            />
            {item.observation_window && (
              <ObservationCounter lng={lng} standing={item.observation_window} />
            )}
            {item.readiness !== 'ready' && (
              <p className="text-sm text-muted-foreground">
                {t(`${PREFIX}.readiness.${item.readiness}`)}
              </p>
            )}
          </div>
          <Switch
            id={id}
            checked={item.enabled}
            busy={busy}
            aria-describedby={statistics ? summaryId : undefined}
            onCheckedChange={enabled => onToggle(item.usage, enabled)}
            className="mt-0.5 shrink-0"
          />
        </div>
        <Disclosure
          icon={SlidersHorizontal}
          title={t(`${PREFIX}.details.toggle`)}
          titleClassName="whitespace-normal break-words"
          surface="nested"
        >
          <div className="space-y-4">
            <p className="text-sm text-muted-foreground">
              {t(`${PREFIX}.usageHelp.${item.usage}`)}
            </p>
            {item.gates.length > 0 && (
              <DetailBlock icon={Gauge} title={t(`${PREFIX}.details.thresholds`)}>
                <p className="text-xs leading-relaxed text-muted-foreground">
                  {t(`${PREFIX}.thresholds.${item.observes ? 'observesHelp' : 'help'}`)}
                </p>
                <JevGateThresholds
                  lng={lng}
                  usage={item.usage}
                  gates={item.gates}
                  statistics={statistics?.gates}
                  busy={busy}
                  onCommit={values => onMoveThresholds(item.usage, values)}
                />
              </DetailBlock>
            )}
            {statistics && (
              <DetailBlock
                icon={Activity}
                title={t(`${PREFIX}.details.statistics`, { count: days })}
              >
                <JevUsageStatisticsPanel
                  lng={lng}
                  observes={item.observes}
                  statistics={statistics}
                />
              </DetailBlock>
            )}
          </div>
        </Disclosure>
      </div>
    </li>
  );
}
