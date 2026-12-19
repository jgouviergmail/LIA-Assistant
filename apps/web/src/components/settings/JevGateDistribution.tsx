'use client';

import { BarChart3 } from '@/lib/icons';
import { SeriesChart } from '@/components/effects/SeriesChart';
import { Disclosure } from '@/components/ui/disclosure';
import { useTranslation } from '@/i18n/client';
import { getIntlLocale, type Language } from '@/i18n/settings';
import { formatNumber, formatPercent } from '@/lib/format';
import {
  agreementBands,
  comparedAgreement,
  concludedShare,
  thresholdBands,
} from '@/lib/jev-statistics';
import type { JevGateKind, JevGateStatistics, JevUsage } from '@/types/jev';

const PREFIX = 'settings.admin.jev.statistics';

/** The keys a gate's figures are said with. */
interface GateWords {
  share: string;
  chart: string;
  help: string;
  count: string;
  secondary: string;
}

/** A gate that concludes or hands back to the existing processing. */
const HANDS_BACK: Omit<GateWords, 'chart'> = {
  share: 'share',
  help: 'chartHelp',
  count: 'concludes',
  secondary: 'handsBack',
};

/**
 * A probability decides on both sides of its threshold (ADR-415): its condition holds
 * or does not, and nothing goes back to another processing.
 */
const WORDS: Record<JevGateKind, GateWords> = {
  choice_confidence: { ...HANDS_BACK, chart: 'chartConfidence' },
  choice_concentration: { ...HANDS_BACK, chart: 'chartConfidence' },
  margin: { ...HANDS_BACK, chart: 'chartMargin' },
  probability: {
    share: 'shareProbability',
    chart: 'chartProbability',
    help: 'chartHelpProbability',
    count: 'holds',
    secondary: 'doesNotHold',
  },
};
/** Fits « 0,90–1,00 » at the chart's 11 px, so the bars keep the room on a phone. */
const BAND_AXIS_WIDTH = 72;

/**
 * What the existing processing decided of the answers the threshold being read would
 * apply: how many it confirmed, among those it decided itself because JEV's answer was
 * not applied. It follows the slider like the share above it, and names the processing
 * that decides for this gate and what counts as confirming: a share means nothing
 * until its reference is said.
 */
function GateAgreementLine({
  lng,
  basis,
  agreement: { agreed, compared, total },
}: {
  lng: Language;
  /** Which processing decides in JEV's place for this gate, and what confirms. */
  basis: string;
  agreement: ReturnType<typeof comparedAgreement>;
}) {
  const { t } = useTranslation(lng, 'translation');
  let sentence: string;
  if (total === 0) {
    sentence = t(`${PREFIX}.fallback.none`);
  } else if (compared === 0) {
    sentence = t(`${PREFIX}.fallback.noneAtThreshold`, { total: formatNumber(total, lng) });
  } else {
    sentence = t(`${PREFIX}.fallback.confirmed`, {
      share: formatPercent(agreed / compared, lng),
      agreed: formatNumber(agreed, lng),
      compared: formatNumber(compared, lng),
    });
  }
  return (
    <p className="text-xs tabular-nums text-muted-foreground">
      {sentence} {basis}
    </p>
  );
}

/**
 * What one gate's judgements of the window conclude at the threshold the slider shows.
 *
 * Read from the buckets alone (`lib/jev-statistics.ts`), so the share follows the slider
 * as it moves, before anything is saved. The bands stack, per tenth of score, the two
 * sides of the threshold, said in the words of the gate's kind (`WORDS`). A gate whose
 * unapplied answers the existing processing decides also says how many it confirmed,
 * at the same threshold and per band.
 */
export function JevGateDistribution({
  lng,
  usage,
  statistics,
  value,
}: {
  lng: Language;
  /** The usage the gate belongs to: its words are keyed by usage and gate. */
  usage: JevUsage;
  statistics: JevGateStatistics;
  /** The threshold being read: the slider's draft while it moves, else the stored one. */
  value: number;
}) {
  const { t } = useTranslation(lng, 'translation');
  const { concluded, total } = concludedShare(statistics.kind, statistics.buckets, value);
  if (total === 0) {
    return <p className="text-xs text-muted-foreground">{t(`${PREFIX}.noJudgement`)}</p>;
  }
  const share = formatPercent(concluded / total, lng, 1);
  const score = (bound: number) =>
    bound.toLocaleString(getIntlLocale(lng), {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  const bands = thresholdBands(statistics.kind, statistics.buckets, value);
  const words = WORDS[statistics.kind];
  const { agreement } = statistics;
  const compared = agreement && comparedAgreement(statistics.kind, agreement, value);
  const band = (from: number, to: number) =>
    t(`${PREFIX}.band`, { from: score(from), to: score(to) });
  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">
        {t(`${PREFIX}.${words.share}`, { share, count: total, total: formatNumber(total, lng) })}
      </p>
      {compared && (
        <GateAgreementLine
          lng={lng}
          basis={t(`settings.admin.jev.fallbackBasis.${usage}.${statistics.key}`)}
          agreement={compared}
        />
      )}
      <Disclosure
        icon={BarChart3}
        title={t(`${PREFIX}.distribution`)}
        titleClassName="whitespace-normal break-words"
        badge={formatNumber(total, lng)}
        surface="primary"
      >
        <div className="space-y-3">
          <SeriesChart
            title={t(`${PREFIX}.${words.chart}`)}
            description={t(`${PREFIX}.${words.help}`)}
            series={{
              slices: bands.map(({ from, to, concludes, handsBack }) => ({
                label: band(from, to),
                count: concludes,
                secondary: handsBack,
              })),
              total,
              kind: 'stacked',
            }}
            emptyLabel={t(`${PREFIX}.noJudgement`)}
            countLabel={t(`${PREFIX}.${words.count}`)}
            secondaryLabel={t(`${PREFIX}.${words.secondary}`)}
            categoryWidth={BAND_AXIS_WIDTH}
            wholeCounts
          />
          {agreement && compared && compared.total > 0 && (
            <SeriesChart
              title={t(`${PREFIX}.fallback.chart`)}
              description={t(`${PREFIX}.fallback.chartHelp`)}
              series={{
                slices: agreementBands(statistics.kind, agreement).map(
                  ({ from, to, agreed, disagreed }) => ({
                    label: band(from, to),
                    count: agreed,
                    secondary: disagreed,
                  })
                ),
                total: compared.total,
                kind: 'stacked',
              }}
              emptyLabel={t(`${PREFIX}.fallback.none`)}
              countLabel={t(`${PREFIX}.fallback.agreed`)}
              secondaryLabel={t(`${PREFIX}.fallback.disagreed`)}
              tone="success"
              categoryWidth={BAND_AXIS_WIDTH}
              wholeCounts
            />
          )}
        </div>
      </Disclosure>
    </div>
  );
}
