'use client';

import { Play, Pause, Square, Pencil } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { useTranslation } from '@/i18n/client';
import { useTrainingWord } from './TrainingWords';
import type { Language } from '@/i18n/settings';
import type { TrainingAction, TrainingPhase } from '@/types/training';

const PHASE_ACTIONS: Record<TrainingPhase, TrainingAction[]> = {
  preparing: ['start'],
  practising: ['pause', 'stop'],
  paused: ['resume', 'stop'],
  review: [],
  closed: [],
};
const ICONS = { start: Play, resume: Play, pause: Pause, stop: Square, close: Square };

/** Free lifecycle controls stand aside while the native connection owns pause and stop. */
export function TheatreControls({
  phase,
  busy,
  runBusy = false,
  canStart,
  nativeHeld,
  lng,
  onAction,
  onEdit,
}: {
  phase: TrainingPhase;
  busy: boolean;
  /**
   * A paid run is under way (`trainingRunBusy`). A start or a resume waits for its end, because
   * the server refuses either while a run is open. So does an edit of the preparation: saved
   * meanwhile, it would revoke the run, a card or a search already paid for.
   */
  runBusy?: boolean;
  canStart: boolean;
  nativeHeld: boolean;
  lng: Language;
  onAction: (action: TrainingAction) => void;
  /** Back to the preparation while the exercise has not started; absent where nobody may write. */
  onEdit?: () => void;
}) {
  const { t } = useTranslation(lng);
  const say = useTrainingWord();
  const actions = nativeHeld ? [] : PHASE_ACTIONS[phase];
  return (
    <>
      {actions.map(action => {
        const starting = action === 'start' || action === 'resume';
        const actionBusy = busy || (starting && runBusy);
        const Icon = ICONS[action];
        return (
          <Button
            key={action}
            variant={starting ? 'default' : 'outline'}
            isLoading={actionBusy}
            disabled={starting && !canStart}
            onClick={() => {
              if (!actionBusy) onAction(action);
            }}
          >
            <Icon className="size-4" aria-hidden="true" />
            {t(say(`theatre.${action}`))}
          </Button>
        );
      })}
      {phase === 'preparing' && onEdit && (
        <Button variant="outline" isLoading={busy || runBusy} onClick={onEdit}>
          <Pencil className="size-4" aria-hidden="true" />
          {t('theatre.edit')}
        </Button>
      )}
    </>
  );
}
