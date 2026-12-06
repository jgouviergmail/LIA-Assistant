'use client';

/**
 * The radio on the dashboard (ADR-324, owner decision Q6): the station's name,
 * what it does, and the one command it accepts now — the header's own, so the
 * click that starts it also starts the station's music (the browser's autoplay
 * rule). Nothing renders where the instance does not offer the radio.
 *
 * The command IS the station's picture (owner request 2026-12-05): its waves are
 * the button, a play mark at their corner off air, a stop mark on air, where the
 * waves move. Named in words for a reader (« Start the radio », « Stop the
 * radio »), pressed while on air.
 *
 * The name is the one the session on air carries once it names it; tuning
 * in, off air and once the session is over, the listener's own name for it
 * (the one the next session will carry), else their language's.
 */
import { Play, RadioSet, Square } from '@/lib/icons';

import { Card, CardContent } from '@/components/ui/card';
import { useRadioStationName } from '@/hooks/useRadioStationName';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import { useRadioStore } from '@/stores/radioStore';

import { useRadioCommand, type RadioCommand } from './RadioControl';

// The station's picture. Off air the bars stand still: they never claim to meter playback,
// nor ask a second player for its sound. On air they move, as the header's set pulses.
const STATION_WAVE_HEIGHTS = [14, 24, 38, 28, 52, 42, 30, 46, 34, 22, 12];
/** How far behind its left neighbour each bar moves on air: a wave, not a block. */
const WAVE_STEP_MS = 90;

/** The waves, pressed to start the station, pressed again to stop it. */
function StationWaves({ command, label }: { command: RadioCommand; label: string }) {
  const Mark = command.onAir ? Square : Play;
  return (
    <button
      type="button"
      onClick={command.run}
      aria-label={label}
      title={label}
      aria-pressed={command.onAir}
      aria-busy={command.busy || undefined}
      aria-disabled={command.busy || undefined}
      className={cn(
        'relative flex size-16 shrink-0 items-center justify-center gap-0.5 rounded-lg border text-primary transition-colors active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 aria-busy:cursor-wait',
        command.onAir
          ? 'border-primary/40 bg-primary/10'
          : 'border-primary/20 bg-primary/5 hover:border-primary/40 hover:bg-primary/10'
      )}
    >
      {STATION_WAVE_HEIGHTS.map((height, index) => (
        <span
          key={index}
          aria-hidden="true"
          className={cn(
            'w-0.5 rounded-full bg-current',
            command.onAir && 'motion-safe:animate-typing-eq'
          )}
          style={{
            height,
            animationDelay: command.onAir ? `${-index * WAVE_STEP_MS}ms` : undefined,
          }}
        />
      ))}
      {/* What a press does, at the picture's corner: play off air, stop on air. */}
      <span
        aria-hidden="true"
        className="absolute -bottom-1.5 -right-1.5 flex size-6 items-center justify-center rounded-full border-2 border-card bg-primary text-primary-foreground shadow-sm"
      >
        <Mark className="size-3 fill-current" />
      </span>
    </button>
  );
}

export function RadioDashboardCard({ lng, enabled }: { lng: Language; enabled: boolean }) {
  const { t } = useTranslation(lng);
  const command = useRadioCommand(enabled);
  // An ended session keeps its name for the bar that says why it ended; the
  // card speaks of the station, which the listener may have renamed since.
  const onAirName = useRadioStore(state =>
    state.view.status === 'ended' ? null : state.view.stationName
  );
  const chosenName = useRadioStationName(enabled);
  if (command === null) return null;
  const name = onAirName ?? chosenName ?? t('radio.station_name');
  return (
    <Card className="min-w-0 overflow-hidden border-primary/15 bg-card shadow-sm">
      <CardContent className="flex items-center gap-4 bg-gradient-to-r from-primary/5 via-transparent to-transparent p-4 sm:gap-5 sm:p-6">
        <StationWaves
          command={command}
          label={t(command.onAir ? 'radio.header.stop' : 'radio.header.start')}
        />
        <div className="min-w-0 space-y-1.5">
          <h2 className="flex items-center gap-2 text-base font-semibold">
            <RadioSet className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            <span className="min-w-0 break-words">{name}</span>
          </h2>
          <p className="break-words text-sm leading-relaxed text-muted-foreground">
            {t('radio.page.subtitle')}
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
