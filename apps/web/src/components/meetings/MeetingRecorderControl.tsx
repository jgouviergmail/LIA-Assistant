'use client';

/**
 * The recording controls outside the composer (ADR-259, owner decision 1).
 *
 * - `MeetingRecorderControl`: the header toggle from `dock` up — the shape of the
 *   voice and execution-mode toggles next to it. Idle, it shows the recorder itself (a
 *   cassette: « record a meeting », owner 2026-12-02); while a meeting is live it shows
 *   the recording dot, pulsing red, with the elapsed time where the row has room (`xl`),
 *   and stops on click.
 * - `useMeetingRecorderMenuAction`: the same two commands as a menu entry for
 *   the logo menu below `dock`, plus the live state that turns the trigger red
 *   (composed with the header's other actions by `DashboardMobileNavMenu`).
 *
 * Neither renders where the recorder is not offered (no provider, no support).
 */

import { CassetteTape, Disc } from '@/lib/icons';

import type { MobileNavAction } from '@/components/dashboard/MobileNavMenu';
import { useMeetingRecorderContext } from '@/components/meetings/MeetingRecorderProvider';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatElapsed } from '@/lib/meetings/format';
import { cn } from '@/lib/utils';
import { useMeetingRecorderStore, type MeetingRecorderPhase } from '@/stores/meetingRecorderStore';

/** Phases during which a click would race the controller. */
const BUSY_PHASES: readonly MeetingRecorderPhase[] = ['starting', 'stopping', 'processing'];

interface RecorderCommand {
  /** True while a meeting exists: the command is Stop. */
  live: boolean;
  busy: boolean;
  run: () => void;
}

/** The one command the recorder accepts now, or `null` where it is not offered. */
function useRecorderCommand(): RecorderCommand | null {
  const recorder = useMeetingRecorderContext();
  if (recorder === null || !recorder.isSupported) return null;
  const busy = BUSY_PHASES.includes(recorder.phase);
  const live = recorder.isLive;
  return {
    live,
    busy,
    run: () => {
      if (busy) return;
      void (live ? recorder.stop() : recorder.start());
    },
  };
}

export interface MeetingRecorderMenuBits {
  action: MobileNavAction;
  live: { label: string } | null;
}

/** The logo-menu entry and the live trigger state, or `null` where not offered. */
export function useMeetingRecorderMenuAction(lng: Language): MeetingRecorderMenuBits | null {
  const { t } = useTranslation(lng);
  const command = useRecorderCommand();
  if (command === null) return null;
  return {
    action: {
      label: t(command.live ? 'meetings.header.stop' : 'meetings.header.record'),
      // The recorder at rest; the recording dot while it runs.
      icon: command.live ? Disc : CassetteTape,
      tone: command.live ? 'destructive' : 'default',
      disabled: command.busy,
      onSelect: command.run,
    },
    live: command.live ? { label: t('meetings.header.live_label') } : null,
  };
}

/**
 * The header's recorder button: record a meeting, or stop the one in progress.
 *
 * Args:
 *   lng: The interface language.
 *   className: Added to the button's own box (the dashboard header passes its
 *     icon slot).
 */
export function MeetingRecorderControl({ lng, className }: { lng: Language; className?: string }) {
  const { t } = useTranslation(lng);
  const command = useRecorderCommand();
  // A zustand selector: this control re-renders once a second while live,
  // never at the level meter's cadence (the reason the context omits both).
  const elapsedSeconds = useMeetingRecorderStore(s => s.elapsedSeconds);
  if (command === null) return null;
  const label = t(command.live ? 'meetings.header.stop' : 'meetings.header.record');
  return (
    <Button
      variant="ghost"
      size="sm"
      className={cn(
        'h-11 w-11 px-0 max-[380px]:h-9 max-[380px]:w-9',
        className,
        command.live && 'xl:w-auto xl:gap-1 xl:px-2'
      )}
      onClick={command.run}
      aria-pressed={command.live}
      aria-disabled={command.busy}
      aria-label={label}
      title={label}
    >
      {command.live ? (
        <Disc
          className="h-[1.2rem] w-[1.2rem] text-destructive animate-pulse"
          aria-hidden="true"
          data-testid="header-recording-dot"
        />
      ) : (
        <CassetteTape className="h-[1.2rem] w-[1.2rem]" aria-hidden="true" />
      )}
      {command.live && (
        <span className="hidden text-xs tabular-nums xl:inline">
          {formatElapsed(elapsedSeconds)}
        </span>
      )}
    </Button>
  );
}
