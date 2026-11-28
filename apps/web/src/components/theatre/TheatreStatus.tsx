'use client';

import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { TheatreDeparture } from './TheatreDeparture';
import { trainingRefusalCode } from '@/lib/training-refusal';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';

export function TheatreStatus({ theatre, lng }: { theatre: TheatreController; lng: Language }) {
  const { t, i18n } = useTranslation(lng);
  const run = theatre.run.result;
  const refusal = theatre.run.refusal ?? trainingRefusalCode(theatre.commands.error);
  const failureKey = `theatre.errors.${run?.failure_code ?? refusal}`;
  // `exists` brands the key it vouches for and the fallback is a plain one: `t` takes one
  // kind or the other, never a mix, so the choice is made as a plain key first.
  const failureShown: string = i18n.exists(failureKey) ? failureKey : 'theatre.refused';
  const failed =
    theatre.commands.status === 'refused' ||
    theatre.run.status === 'refused' ||
    !!run?.failure_code;
  // With nothing to say the block leaves no gap in the page's rhythm.
  return (
    <div className="space-y-3 empty:hidden">
      <TheatreDeparture ownerId={theatre.ownerId} lng={lng} />
      {theatre.sequenceError && (
        <InfoBox variant="error" role="alert" className="bg-card text-sm text-destructive">
          {t('theatre.read_error')}
        </InfoBox>
      )}
      {theatre.workspace.data?.unfinished_live && (
        <InfoBox role="status" className="bg-card text-sm">
          {t('theatre.live.occupied')}
        </InfoBox>
      )}
      {failed && (
        <InfoBox variant="error" role="alert" className="bg-card text-sm text-destructive">
          {t(failureShown)}
        </InfoBox>
      )}
      {theatre.commands.status === 'uncertain' && (
        <InfoBox variant="warning" role="status" className="space-y-3 bg-card">
          <p className="text-sm">{t('theatre.command_uncertain')}</p>
          <Button variant="outline" onClick={() => void theatre.commands.retry()}>
            {t('theatre.retry_command')}
          </Button>
        </InfoBox>
      )}
      {theatre.run.status === 'uncertain' && (
        <InfoBox variant="warning" role="status" className="space-y-3 bg-card">
          <p className="text-sm">{t('theatre.run_uncertain')}</p>
          <Button variant="outline" onClick={() => void theatre.run.recover()}>
            {t('theatre.recover_run')}
          </Button>
        </InfoBox>
      )}
    </div>
  );
}
