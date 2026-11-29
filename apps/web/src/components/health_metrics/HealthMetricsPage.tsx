'use client';

/** Personal health readings and data management, separate from ingestion settings. */
import { useCallback, useState } from 'react';
import { Activity, BarChart3, HeartPulse, Trash2 } from '@/lib/icons';
import { toast } from 'sonner';
import {
  useHealthMetrics,
  type HealthMetricsPeriod,
  type HealthMetricsAggregateResponse,
} from '@/hooks/useHealthMetrics';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { HealthMetricsCharts } from './HealthMetricsCharts';
import { SectionHeader } from '@/components/ui/section-header';
import { Disclosure } from '@/components/ui/disclosure';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { formatNumber } from '@/lib/format';
import { cn } from '@/lib/utils';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog';

const PERIOD_VALUES: HealthMetricsPeriod[] = ['hour', 'day', 'week', 'month', 'year'];

export function HealthMetricsPage({ lng }: { lng: Language }) {
  const { t } = useTranslation(lng, 'translation');
  const [period, setPeriod] = useState<HealthMetricsPeriod>('day');
  const { aggregate, isLoading, error, isDeleting, deleteKind, deleteAll } = useHealthMetrics(
    period,
    'data'
  );
  const handleDeleteKind = useCallback(
    async (kind: 'heart_rate' | 'steps') => {
      try {
        const result = await deleteKind(kind);
        if (result) toast.success(t('healthMetrics.management.deleted'));
      } catch {
        toast.error(t('common.error'));
      }
    },
    [deleteKind, t]
  );
  const handleDeleteAll = useCallback(async () => {
    try {
      const result = await deleteAll();
      if (result) toast.success(t('healthMetrics.management.deletedAll'));
    } catch {
      toast.error(t('common.error'));
    }
  }, [deleteAll, t]);

  return (
    <div className="min-w-0 space-y-6">
      <SectionHeader
        level={1}
        icon={HeartPulse}
        title={t('healthMetrics.title')}
        description={t('healthMetrics.page_description')}
      />
      {/* Shared period selector */}
      <div className="flex items-center gap-3">
        <Label htmlFor="hm-period" className="text-sm">
          {t('healthMetrics.charts.periodLabel')}
        </Label>
        <Select value={period} onValueChange={value => setPeriod(value as HealthMetricsPeriod)}>
          <SelectTrigger id="hm-period" className="w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {PERIOD_VALUES.map(value => (
              <SelectItem key={value} value={value}>
                {t(`healthMetrics.charts.period.${value}`, value)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {isLoading && <span className="text-xs text-muted-foreground">{t('common.loading')}</span>}
      </div>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {t('common.error')}
        </p>
      )}

      <HealthStatistics aggregate={aggregate} lng={lng} />
      <Disclosure defaultOpen icon={BarChart3} title={t('healthMetrics.charts.title')}>
        <div className="pb-2">
          <HealthMetricsCharts lng={lng} aggregate={aggregate} period={period} />
        </div>
      </Disclosure>
      <Disclosure icon={Trash2} title={t('healthMetrics.management.title')}>
        <div className="space-y-3 pb-2">
          <DeleteTile
            lng={lng}
            busy={isDeleting}
            triggerLabel={t('healthMetrics.management.deleteHr')}
            alertTitle={t(
              'healthMetrics.management.deleteHrTitle',
              'Supprimer toutes les fréquences cardiaques ?'
            )}
            alertDescription={t(
              'healthMetrics.management.deleteHrDescription',
              'Toutes les mesures de fréquence cardiaque seront supprimées. Les pas seront conservés.'
            )}
            onConfirm={() => handleDeleteKind('heart_rate')}
          />
          <DeleteTile
            lng={lng}
            busy={isDeleting}
            triggerLabel={t('healthMetrics.management.deleteSteps')}
            alertTitle={t(
              'healthMetrics.management.deleteStepsTitle',
              'Supprimer tous les compteurs de pas ?'
            )}
            alertDescription={t(
              'healthMetrics.management.deleteStepsDescription',
              'Toutes les mesures de pas seront supprimées. Les fréquences cardiaques seront conservées.'
            )}
            onConfirm={() => handleDeleteKind('steps')}
          />
          <DeleteTile
            lng={lng}
            busy={isDeleting}
            destructive
            triggerLabel={t('healthMetrics.management.deleteAll')}
            alertTitle={t(
              'healthMetrics.management.deleteAllTitle',
              'Effacer toutes les données santé ?'
            )}
            alertDescription={t(
              'healthMetrics.management.deleteAllDescription',
              "Toutes les lignes seront supprimées définitivement. Vos jetons d'ingestion restent actifs."
            )}
            onConfirm={handleDeleteAll}
          />
        </div>
      </Disclosure>
    </div>
  );
}

/** Statistics share one received aggregate and never turn an unavailable read into zero. */
function healthStatValues(aggregate: HealthMetricsAggregateResponse | undefined, lng: Language) {
  const points = aggregate?.points ?? [];
  const lows = points.flatMap(point =>
    point.heart_rate_min === null ? [] : [point.heart_rate_min]
  );
  const highs = points.flatMap(point =>
    point.heart_rate_max === null ? [] : [point.heart_rate_max]
  );
  const steps = points.flatMap(point => (point.steps_total === null ? [] : [point.steps_total]));
  return [
    { key: 'hrAvg', value: healthValue(aggregate?.averages.heart_rate_avg, lng, ' bpm') },
    { key: 'hrMin', value: healthValue(Math.min(...lows), lng, ' bpm') },
    { key: 'hrMax', value: healthValue(Math.max(...highs), lng, ' bpm') },
    { key: 'stepsAvg', value: healthValue(aggregate?.averages.steps_per_day_avg, lng) },
    {
      key: 'stepsTotal',
      value: healthValue(steps.length ? steps.reduce((sum, value) => sum + value, 0) : null, lng),
    },
  ];
}

/** A figure in the app's language (« 9,279 », « 9 279 »), or a dash when there is none. */
function healthValue(value: number | null | undefined, lng: Language, unit = ''): string {
  return value != null && Number.isFinite(value)
    ? `${formatNumber(Math.round(value), lng)}${unit}`
    : '—';
}

function HealthStatistics({
  aggregate,
  lng,
}: {
  aggregate: HealthMetricsAggregateResponse | undefined;
  lng: Language;
}) {
  const { t } = useTranslation(lng, 'translation');
  const formatInstant = (instant: string) =>
    new Date(instant).toLocaleString(lng, {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
    });
  return (
    <Disclosure defaultOpen icon={Activity} title={t('healthMetrics.stats.title')}>
      {aggregate && (
        <p className="mb-3 text-xs text-muted-foreground">
          {t('healthMetrics.stats.windowLabel')}:{' '}
          <span className="font-mono">
            {formatInstant(aggregate.from_ts)} → {formatInstant(aggregate.to_ts)}
          </span>
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 pb-2">
        {healthStatValues(aggregate, lng).map(({ key, value }) => (
          <StatTile key={key} label={t(`healthMetrics.stats.${key}`)} value={value} />
        ))}
      </div>
    </Disclosure>
  );
}

function StatTile({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border bg-card px-3 py-2">
      <p className="text-xs uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="mt-1 text-lg font-semibold tabular-nums">{value}</p>
    </div>
  );
}

interface DeleteTileProps {
  lng: Language;
  /** A deletion is on its way: the trigger refuses, focusable. */
  busy: boolean;
  destructive?: boolean;
  triggerLabel: string;
  alertTitle: string;
  alertDescription: string;
  onConfirm: () => Promise<unknown>;
}

function DeleteTile({
  lng,
  busy,
  destructive,
  triggerLabel,
  alertTitle,
  alertDescription,
  onConfirm,
}: DeleteTileProps) {
  const { t } = useTranslation(lng, 'translation');
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        {/* Refusing while a deletion runs, never `disabled`: the confirmation hands the focus
            back to this very trigger, and a disabled one would drop it to the page. */}
        <Button
          type="button"
          variant={destructive ? 'destructive' : 'outline'}
          aria-disabled={busy || undefined}
          onClick={event => {
            if (busy) event.preventDefault();
          }}
          className={cn(
            destructive ? 'w-full justify-start' : 'w-full justify-start bg-card',
            'aria-disabled:cursor-not-allowed aria-disabled:opacity-60'
          )}
        >
          <Trash2 className="h-4 w-4 mr-2" />
          {triggerLabel}
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{alertTitle}</AlertDialogTitle>
          <AlertDialogDescription>{alertDescription}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={() => void onConfirm()}>
            {t('common.confirm')}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
