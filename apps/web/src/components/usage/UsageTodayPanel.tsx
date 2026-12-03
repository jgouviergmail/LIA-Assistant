'use client';

/**
 * What a section's AI cost its reader today (owner, 2026-12-02): a discreet block that
 * unfolds into one line per function — the calls made, the tokens read and written, the
 * amount billed — what the section did on its own apart from what was asked of it, each
 * automatic function beside the switch that stops it.
 *
 * The figures are the server's (the usage ledger): nothing is counted here. The block has no
 * section of its own: News and Media mount it with their own words and their own switches.
 */

import Link from 'next/link';
import { useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Disclosure } from '@/components/ui/disclosure';
import { ReadFailure } from '@/components/ui/read-failure';
import { Switch } from '@/components/ui/switch';
import { useAuth } from '@/hooks/useAuth';
import type { Language } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import { formatCompactNumber, formatDate, formatEuro, formatNumber } from '@/lib/format';
import { Gauge } from '@/lib/icons';
import type { UsageLine, UsageToday, UsageTrigger } from '@/types/usage';

/** The switch of a function the section runs on its own. */
export interface UsageControl {
  checked: boolean;
  /** Whether this change is still on its way. */
  busy: boolean;
  onChange: (on: boolean) => void;
}

interface UsageRead {
  data: UsageToday | undefined;
  loading: boolean;
  refreshing: boolean;
  error: Error | null;
  refetch: () => Promise<void>;
}

/** A billed amount: thousandths of a euro, a figure more for what is smaller than one. */
function amount(value: string | number, lng: Language): string {
  const euros = Number(value);
  return formatEuro(euros, euros > 0 && euros < 0.001 ? 4 : 3, lng);
}

const ZERO = { calls: 0, input_tokens: 0, output_tokens: 0, cost_eur: '0' };

/**
 * The lines to draw under a trigger: the day's own, and — among what the section does on its
 * own — every function that has a switch, used today or not: what can be switched on again
 * must be on the screen.
 */
function linesOf(
  day: UsageToday,
  trigger: UsageTrigger,
  controls: Partial<Record<string, UsageControl>>
): UsageLine[] {
  const lines = day.lines.filter(line => line.trigger === trigger);
  if (trigger !== 'automatic') return lines;
  const idle = Object.keys(controls)
    .filter(feature => controls[feature] && !lines.some(line => line.feature === feature))
    .map(feature => ({ feature, trigger, ...ZERO }));
  return [...lines, ...idle];
}

function Line({
  line,
  label,
  control,
  lng,
}: {
  line: UsageLine;
  label: string;
  control: UsageControl | undefined;
  lng: Language;
}) {
  const { t } = useTranslation();
  return (
    <li className="flex items-start justify-between gap-3 px-3 py-2">
      <div className="min-w-0 space-y-0.5">
        <p className="break-words text-sm font-medium [overflow-wrap:anywhere]">{label}</p>
        <p className="text-xs tabular-nums text-muted-foreground">
          {line.calls > 0
            ? [
                t('usage.today.calls', { count: line.calls }),
                t('usage.today.tokens', {
                  read: formatCompactNumber(line.input_tokens, lng),
                  written: formatCompactNumber(line.output_tokens, lng),
                }),
                amount(line.cost_eur, lng),
              ].join(' · ')
            : t('usage.today.unused')}
        </p>
      </div>
      {control ? (
        <Switch
          className="mt-0.5"
          checked={control.checked}
          busy={control.busy}
          onCheckedChange={control.onChange}
          aria-label={t('usage.today.switch', { feature: label })}
        />
      ) : null}
    </li>
  );
}

function Lines({
  title,
  lines,
  featureLabel,
  controls,
  lng,
}: {
  title: string;
  lines: readonly UsageLine[];
  featureLabel: (feature: string) => string;
  controls: Partial<Record<string, UsageControl>>;
  lng: Language;
}) {
  if (lines.length === 0) return null;
  return (
    <section className="space-y-1.5" aria-label={title}>
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
        {title}
      </h3>
      <ul className="divide-y rounded-lg border bg-background">
        {lines.map(line => (
          <Line
            key={`${line.trigger}:${line.feature}`}
            line={line}
            label={featureLabel(line.feature)}
            control={line.trigger === 'automatic' ? controls[line.feature] : undefined}
            lng={lng}
          />
        ))}
      </ul>
    </section>
  );
}

/** The day's total against its allowance where the section has one, and when it starts again. */
function DayTotal({ day, lng }: { day: UsageToday; lng: Language }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const time = formatDate(day.resets_at, lng, {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: accountTimezone(user),
  });
  return (
    <p className="text-sm">
      <span className="font-medium tabular-nums">
        {day.allowance_eur !== null
          ? t('usage.today.of_allowance', {
              spent: amount(day.cost_eur, lng),
              allowance: formatEuro(Number(day.allowance_eur), 2, lng),
            })
          : amount(day.cost_eur, lng)}
      </span>{' '}
      <span className="text-muted-foreground">{t('usage.today.resets', { time })}</span>
    </p>
  );
}

export function UsageTodayPanel({
  read,
  lng,
  featureLabel,
  controls = {},
  settingsHref,
  note,
}: {
  read: UsageRead;
  lng: Language;
  /** A function's name in the section's own words. */
  featureLabel: (feature: string) => string;
  /** The switch of each function the section runs on its own, by function. */
  controls?: Partial<Record<string, UsageControl>>;
  /** Where the section's AI choices are set. */
  settingsHref: string;
  /** What the section adds under the lines (what a switch does not cover). */
  note?: ReactNode;
}) {
  const { t } = useTranslation();
  const day = read.data;
  const body = useRef<HTMLDivElement>(null);
  return (
    <Disclosure
      icon={Gauge}
      title={t('usage.today.title')}
      meta={
        day ? (
          <span className="tabular-nums">
            {amount(day.cost_eur, lng)} · {t('usage.today.calls', { count: day.calls })}
          </span>
        ) : null
      }
      // Opened, the day is read again: a figure looked at is the figure of now.
      onOpenChange={open => {
        if (open) void read.refetch().catch(() => undefined);
      }}
    >
      <div
        ref={body}
        tabIndex={-1}
        className="space-y-3 focus-visible:outline-none"
        aria-busy={read.refreshing}
      >
        <ReadFailure
          reads={[read]}
          message={t('usage.today.read_failed')}
          retryLabel={t('common.retry')}
          // The Retry leaves once the day is read: the keyboard stays in the block it was in.
          onRecovered={() => body.current?.focus()}
        />
        {day ? (
          <>
            <DayTotal day={day} lng={lng} />
            <Lines
              title={t('usage.today.automatic')}
              lines={linesOf(day, 'automatic', controls)}
              featureLabel={featureLabel}
              controls={controls}
              lng={lng}
            />
            <Lines
              title={t('usage.today.asked')}
              lines={linesOf(day, 'asked', controls)}
              featureLabel={featureLabel}
              controls={controls}
              lng={lng}
            />
            {day.calls === 0 ? (
              <p className="text-sm text-muted-foreground">{t('usage.today.empty')}</p>
            ) : null}
            <p className="text-xs text-muted-foreground">
              {t('usage.today.total_tokens', {
                read: formatNumber(day.input_tokens, lng),
                written: formatNumber(day.output_tokens, lng),
              })}
            </p>
            {note}
            <Link
              href={settingsHref}
              className="inline-flex min-h-7 items-center rounded-lg text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {t('usage.today.settings')}
            </Link>
          </>
        ) : null}
      </div>
    </Disclosure>
  );
}
