'use client';

import { useId } from 'react';
import { SeriesChart } from '@/components/effects/SeriesChart';
import { JevFigure, JevFigures } from '@/components/settings/JevFigures';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatEuro, formatNumber, formatPercent } from '@/lib/format';
import type { JevUsageStatistics } from '@/types/jev';

const PREFIX = 'settings.admin.jev.statistics';
/** The sums this page has words for; a name a newer server sends is shown as it is. */
const TALLIES = ['added_facts', 'passing_facts_recalled', 'safety_alerts'] as const;

/**
 * What a usage counted of its own work over the window: one figure per name its
 * registry entry declares, in the server's order, zeros included — a sum nothing
 * fed is a fact about the period, not an absence.
 */
function Tallies({ lng, tallies }: { lng: Language; tallies: Record<string, number> }) {
  const { t } = useTranslation(lng, 'translation');
  const titleId = useId();
  const helpId = useId();
  const label = (name: string) =>
    TALLIES.some(known => known === name) ? t(`${PREFIX}.tallies.${name}`) : name;
  return (
    <div role="group" aria-labelledby={titleId} aria-describedby={helpId} className="space-y-2">
      <p className="text-sm font-medium">
        <span id={titleId}>{t(`${PREFIX}.talliesTitle`)}</span>
        <span id={helpId} className="block text-xs font-normal text-muted-foreground">
          {t(`${PREFIX}.talliesHelp`)}
        </span>
      </p>
      <JevFigures>
        {Object.entries(tallies).map(([name, count]) => (
          <JevFigure key={name} ground="background" label={label(name)}>
            {formatNumber(count, lng)}
          </JevFigure>
        ))}
      </JevFigures>
    </div>
  );
}

/**
 * One usage's window: what it cost, how many of its operations concluded, how they
 * ended and what it counted of its own work. Every count is the server's: nothing is
 * added up here.
 */
export function JevUsageStatisticsPanel({
  lng,
  observes,
  statistics,
}: {
  lng: Language;
  /** The usage applies nothing: what « concluded » counts for it is an answer it kept. */
  observes: boolean;
  statistics: JevUsageStatistics;
}) {
  const { t } = useTranslation(lng, 'translation');
  const outcomes = Object.entries(statistics.outcomes).sort((a, b) => b[1] - a[1]);
  const latency = statistics.latency_p50_ms;
  const concluded = observes ? 'observedLine' : 'concludedLine';
  return (
    <div className="space-y-3">
      {/* The panel stands in a usage's fold, on the page's ground. */}
      <JevFigures>
        <JevFigure ground="background" label={t(`${PREFIX}.calls`)}>
          {formatNumber(statistics.calls, lng)}
        </JevFigure>
        <JevFigure ground="background" label={t(`${PREFIX}.cost`)}>
          {formatEuro(statistics.cost_eur, 4, lng)}
        </JevFigure>
        <JevFigure ground="background" label={t(`${PREFIX}.latency`)}>
          {latency === null
            ? t(`${PREFIX}.noValue`)
            : t(`${PREFIX}.latencyValue`, { value: formatNumber(latency, lng) })}
        </JevFigure>
      </JevFigures>
      {statistics.operations === 0 ? (
        <p className="text-sm text-muted-foreground">{t(`${PREFIX}.noDecision`)}</p>
      ) : (
        <>
          <p className="text-sm tabular-nums">
            {t(`${PREFIX}.${concluded}`, {
              concluded: formatNumber(statistics.concluded, lng),
              operations: formatNumber(statistics.operations, lng),
              share: formatPercent(statistics.concluded / statistics.operations, lng),
            })}
          </p>
          <SeriesChart
            title={t(`${PREFIX}.outcomesTitle`)}
            description={t(`${PREFIX}.outcomesHelp`)}
            series={{
              slices: outcomes.map(([label, count]) => ({ label, count, secondary: 0 })),
              total: statistics.operations,
              kind: 'count',
            }}
            emptyLabel={t(`${PREFIX}.noDecision`)}
            countLabel={t(`${PREFIX}.operations`)}
            wholeCounts
          />
        </>
      )}
      {Object.keys(statistics.tallies).length > 0 && (
        <Tallies lng={lng} tallies={statistics.tallies} />
      )}
    </div>
  );
}
