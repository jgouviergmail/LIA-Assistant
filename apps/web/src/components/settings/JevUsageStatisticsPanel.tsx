'use client';

import { SeriesChart } from '@/components/effects/SeriesChart';
import { JevFigure, JevFigures } from '@/components/settings/JevFigures';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatEuro, formatNumber, formatPercent } from '@/lib/format';
import type { JevAgreementRow, JevUsageStatistics } from '@/types/jev';

const PREFIX = 'settings.admin.jev.statistics';
/** The observer's three answers, in the order the question lists them. */
const VERDICTS = ['useful', 'empty', 'uncertain'] as const;

function AgreementTable({ lng, rows }: { lng: Language; rows: JevAgreementRow[] }) {
  const { t } = useTranslation(lng, 'translation');
  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">{t(`${PREFIX}.noObservation`)}</p>;
  }
  const count = (verdict: string, proposed: boolean) =>
    rows
      .filter(row => row.verdict === verdict && row.proposed === proposed)
      .reduce((sum, row) => sum + row.count, 0);
  const verdicts = [
    ...VERDICTS,
    ...new Set(rows.map(row => row.verdict).filter(v => !VERDICTS.some(known => known === v))),
  ];
  const label = (verdict: string) =>
    VERDICTS.some(known => known === verdict) ? t(`${PREFIX}.verdicts.${verdict}`) : verdict;
  return (
    <table className="w-full table-fixed text-sm">
      <caption className="pb-2 text-left text-sm font-medium">
        {t(`${PREFIX}.agreementTitle`)}
        <span className="block text-xs font-normal text-muted-foreground">
          {t(`${PREFIX}.agreementHelp`)}
        </span>
      </caption>
      <thead>
        <tr className="border-b border-border text-xs text-muted-foreground">
          <th scope="col" className="py-1 text-left font-medium">
            {t(`${PREFIX}.verdictHeader`)}
          </th>
          <th scope="col" className="break-words py-1 text-right font-medium">
            {t(`${PREFIX}.proposed`)}
          </th>
          <th scope="col" className="break-words py-1 text-right font-medium">
            {t(`${PREFIX}.notProposed`)}
          </th>
        </tr>
      </thead>
      <tbody>
        {verdicts.map(verdict => (
          <tr key={verdict} className="border-b border-border last:border-0">
            <th scope="row" className="py-1 text-left font-normal">
              {label(verdict)}
            </th>
            <td className="py-1 text-right tabular-nums">
              {formatNumber(count(verdict, true), lng)}
            </td>
            <td className="py-1 text-right tabular-nums">
              {formatNumber(count(verdict, false), lng)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/**
 * One usage's window: what it cost, how many of its operations concluded, how they
 * ended and, for an observer, how its verdicts compare with what the extractor itself
 * proposed. Every count is the server's: nothing is added up here.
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
      {statistics.agreement !== null && <AgreementTable lng={lng} rows={statistics.agreement} />}
    </div>
  );
}
