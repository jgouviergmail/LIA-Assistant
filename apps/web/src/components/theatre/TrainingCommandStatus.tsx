'use client';

import { Button } from '@/components/ui/button';
import { trainingRefusalCode } from '@/lib/training-refusal';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { useTrainingCommand } from '@/hooks/useTrainingCommand';

/** Free commands recover the same receipt; an unknown acknowledgment never mints another command. */
export function TrainingCommandStatus({
  commands,
  lng,
}: {
  commands: ReturnType<typeof useTrainingCommand>;
  lng: Language;
}) {
  const { t, i18n } = useTranslation(lng);
  if (commands.status === 'uncertain')
    return (
      <div role="status" className="space-y-2">
        <p className="text-sm">{t('theatre.command_uncertain')}</p>
        <Button variant="outline" onClick={() => void commands.retry()}>
          {t('theatre.retry_command')}
        </Button>
      </div>
    );
  if (commands.status !== 'refused') return null;
  const key = `theatre.errors.${trainingRefusalCode(commands.error)}`;
  // `exists` brands the key it vouches for and the fallback is a plain one: `t` takes one
  // kind or the other, never a mix, so the choice is made as a plain key first.
  const shown: string = i18n.exists(key) ? key : 'theatre.refused';
  return (
    <p role="alert" className="text-sm text-destructive">
      {t(shown)}
    </p>
  );
}
