'use client';

import { Mic, MicOff, Pause, Play, Square } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { TheatreLiveUsage } from './TheatreLiveUsage';
import { useTranslation } from '@/i18n/client';
import { useTrainingWord } from './TrainingWords';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import type { TrainingVoiceController } from '@/hooks/useTrainingVoice';
import { liveRefusalKey, liveStateKey, liveVoiceNoticeKey } from '@/lib/theatre-live-offer';
import { useLiveStore } from '@/stores/liveStore';
import type { TrainingAttempt } from '@/types/training';

/** Explicit connection controls for the same native audio owner, confined to this rehearsal. */
export function TheatreVoice({
  theatre,
  voice,
  attempt,
  lng,
}: {
  theatre: TheatreController;
  voice: TrainingVoiceController;
  attempt: TrainingAttempt;
  lng: Language;
}) {
  const { t } = useTranslation(lng);
  const say = useTrainingWord();
  const refusal = liveRefusalKey(theatre.workspace.data);
  const outcome = useLiveStore(state => state.outcome);
  const failure = voice.startFailureOf(attempt.id);
  const connection = voice.connection?.attempt_id === attempt.id ? voice.connection : null;
  // The provider named no voice of the practised language: said, never silent.
  const voiceNotice = liveVoiceNoticeKey(connection);
  // The panel says where the connection stands and offers its acts: the
  // rehearsal starts with the microphone, so nothing here explains a second step.
  return (
    <div className="space-y-3 rounded-lg border p-4">
      <h3 className="font-medium">{t('theatre.live.title')}</h3>
      <p role="status" className="text-sm">
        {t(liveStateKey(voice.state, outcome))}
      </p>
      {failure && (
        <p role="alert" className="text-sm text-destructive">
          {t(failure)}
        </p>
      )}
      {voiceNotice && (
        <p role="note" className="text-sm text-warning">
          {t(voiceNotice)}
        </p>
      )}
      {voice.held ? (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={voice.toggleMute}
              disabled={voice.state !== 'active'}
            >
              {voice.muted ? (
                <MicOff className="size-4" aria-hidden="true" />
              ) : (
                <Mic className="size-4" aria-hidden="true" />
              )}
              {t(voice.muted ? 'theatre.live.unmute' : 'theatre.live.mute')}
            </Button>
            <Button
              variant="outline"
              onClick={() => void voice.pause()}
              disabled={voice.state !== 'active'}
            >
              <Pause className="size-4" aria-hidden="true" />
              {t(say('theatre.pause'))}
            </Button>
            <Button variant="outline" onClick={() => void voice.stop()}>
              <Square className="size-4" aria-hidden="true" />
              {t(say('theatre.stop'))}
            </Button>
            {voice.state === 'uncertain' && (
              <Button variant="outline" onClick={() => void voice.retryClose()}>
                {t('theatre.live.retry_close')}
              </Button>
            )}
          </div>
        </div>
      ) : (
        attempt.phase === 'practising' && (
          <div className="space-y-2">
            <Button
              disabled={refusal !== null || !voice.canStart}
              onClick={() => void voice.start(attempt)}
            >
              <Play className="size-4" aria-hidden="true" />
              {t('theatre.live.connect')}
            </Button>
            {refusal && <p className="text-sm text-muted-foreground">{t(refusal)}</p>}
          </div>
        )
      )}
      <TheatreLiveUsage
        retained={voice.usage[attempt.id]}
        persisted={attempt.usage.personal_live}
        current={connection}
        lng={lng}
      />
    </div>
  );
}
