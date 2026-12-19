'use client';

import { useId, useRef, useState } from 'react';
import { JevGateDistribution } from '@/components/settings/JevGateDistribution';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Slider } from '@/components/ui/slider';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { JevGateStatistics, JevGateStatus, JevUsage } from '@/types/jev';

const PREFIX = 'settings.admin.jev.thresholds';

/** A threshold lives at the hundredth: JEV reports its probabilities at that precision. */
function toHundredth(value: number): number {
  return Math.round(value * 100) / 100;
}

function formatThreshold(value: number, lng: Language): string {
  return value.toLocaleString(lng, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** What a simulation offers: the real value it leaves standing, and its two ways out. */
function SimulationActions({
  lng,
  stored,
  applying,
  busy,
  onApply,
  onBackToReal,
}: {
  lng: Language;
  /** The value the instance still applies. */
  stored: number;
  /** This row's Apply is the act in flight. */
  applying: boolean;
  busy: boolean;
  onApply: () => void;
  onBackToReal: () => void;
}) {
  const { t } = useTranslation(lng, 'translation');
  return (
    <div className="flex flex-wrap items-center gap-2">
      <p className="basis-full text-xs leading-relaxed text-muted-foreground">
        {t(`${PREFIX}.simulationHelp`, { value: formatThreshold(stored, lng) })}
      </p>
      <Button
        size="sm"
        isLoading={applying && busy}
        aria-disabled={busy || undefined}
        onClick={onApply}
      >
        {t(`${PREFIX}.apply`)}
      </Button>
      <Button variant="outline" size="sm" aria-disabled={busy || undefined} onClick={onBackToReal}>
        {t(`${PREFIX}.backToReal`)}
      </Button>
    </div>
  );
}

/** What kind of threshold this is, and when it holds for a whole call. */
function GateHelp({ lng, gate }: { lng: Language; gate: JevGateStatus }) {
  const { t } = useTranslation(lng, 'translation');
  const notes = [
    gate.kind === 'margin' ? `${PREFIX}.marginHelp` : null,
    gate.kind === 'probability' ? `${PREFIX}.probabilityHelp` : null,
    gate.scope === 'all' ? `${PREFIX}.scopeAll` : null,
  ].filter(note => note !== null);
  return (
    <>
      {notes.map(note => (
        <p key={note} className="text-xs leading-relaxed text-muted-foreground">
          {t(note)}
        </p>
      ))}
    </>
  );
}

interface GateRowProps {
  lng: Language;
  usage: JevUsage;
  gate: JevGateStatus;
  /** The window's judgements of this gate, once read. */
  statistics: JevGateStatistics | undefined;
  busy: boolean;
  onCommit: (values: Record<string, number>) => Promise<void>;
}

/**
 * One gate: its slider within the published bounds, its default, its way back to it.
 *
 * Moving the slider SIMULATES (owner request 2026-12-18): the share and the distribution
 * below follow the value under the thumb, and nothing is written until « Apply ». The
 * real value shows the real figures again — back on its notch, or with « Back to the
 * real value ». A simulation exists only while it differs from the stored value, so a
 * successful Apply ends it and a failed one keeps it, to try again. « Restore default »
 * stays one explicit act on the stored value.
 */
function GateRow({ lng, usage, gate, statistics, busy, onCommit }: GateRowProps) {
  const { t } = useTranslation(lng, 'translation');
  const [simulated, setSimulated] = useState<number | null>(null);
  // This row's Apply is the act in flight: only its button spins, while the section is busy.
  const [applying, setApplying] = useState(false);
  const sliderRoot = useRef<HTMLSpanElement>(null);
  const labelId = useId();
  // Adjusted during render: a simulation that reached the stored value (applied, or the
  // thumb back on its notch) is no simulation, and must not come back if the stored
  // value moves later.
  if (simulated !== null && simulated === gate.value) setSimulated(null);
  const simulating = simulated !== null && simulated !== gate.value;
  const label = t(`settings.admin.jev.gates.${usage}.${gate.key}`);
  const value = simulating ? simulated : gate.value;
  const shown = formatThreshold(value, lng);

  // A button that leaves once its act is done hands the keyboard to the control it
  // acted on, never to the document.
  const focusSlider = () =>
    sliderRoot.current?.querySelector<HTMLElement>('[role="slider"]')?.focus();
  const apply = () => {
    if (busy) return;
    focusSlider();
    setApplying(true);
    void onCommit({ [gate.key]: value }).finally(() => setApplying(false));
  };
  const backToReal = () => {
    if (busy) return;
    focusSlider();
    setSimulated(null);
  };
  const reset = () => {
    if (busy) return;
    focusSlider();
    setSimulated(null);
    void onCommit({ [gate.key]: gate.default });
  };

  return (
    // A group named by its gate: a usage's resets read « Restore default » each, and
    // the group is what tells them apart.
    <div role="group" aria-labelledby={labelId} className="space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <span id={labelId} className="text-sm font-medium">
          {label}
        </span>
        <span className="flex shrink-0 items-center gap-2">
          {simulating && (
            <Badge variant="warning" size="sm">
              {t(`${PREFIX}.simulation`)}
            </Badge>
          )}
          <span className="text-sm tabular-nums text-primary">{shown}</span>
        </span>
      </div>
      <Slider
        ref={sliderRoot}
        value={[value]}
        min={gate.minimum}
        max={gate.maximum}
        step={0.01}
        onValueChange={([next]) => {
          if (!busy) setSimulated(toHundredth(next));
        }}
        aria-label={t(`${PREFIX}.sliderLabel`, { gate: label })}
        thumbProps={{ 'aria-valuetext': shown, 'aria-disabled': busy }}
      />
      {simulating && (
        <SimulationActions
          lng={lng}
          stored={gate.value}
          applying={applying}
          busy={busy}
          onApply={apply}
          onBackToReal={backToReal}
        />
      )}
      <div className="flex min-h-8 flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span>{t(`${PREFIX}.default`, { value: formatThreshold(gate.default, lng) })}</span>
        {gate.value !== gate.default && (
          <Button variant="ghost" size="sm" aria-disabled={busy || undefined} onClick={reset}>
            {t(`${PREFIX}.reset`)}
          </Button>
        )}
      </div>
      <GateHelp lng={lng} gate={gate} />
      {statistics && (
        <JevGateDistribution lng={lng} usage={usage} statistics={statistics} value={value} />
      )}
    </div>
  );
}

/** The thresholds of one JEV usage (ADR-374), each within the bounds the server publishes. */
export function JevGateThresholds({
  lng,
  usage,
  gates,
  statistics,
  busy,
  onCommit,
}: {
  lng: Language;
  usage: JevUsage;
  gates: JevGateStatus[];
  /** The window's judgements of each gate, once read. */
  statistics: JevGateStatistics[] | undefined;
  busy: boolean;
  onCommit: (values: Record<string, number>) => Promise<void>;
}) {
  return (
    <div className="space-y-5">
      {gates.map(gate => (
        <GateRow
          key={gate.key}
          lng={lng}
          usage={usage}
          gate={gate}
          statistics={statistics?.find(entry => entry.key === gate.key)}
          busy={busy}
          onCommit={onCommit}
        />
      ))}
    </div>
  );
}
