'use client';

import { useRef, type RefObject } from 'react';
import { Trash2 } from '@/lib/icons';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { useConfirm } from '@/components/ui/use-confirm';
import { useTranslation } from '@/i18n/client';
import { useTrainingWord } from './TrainingWords';
import type { Language } from '@/i18n/settings';
import type { TheatreController } from '@/hooks/useTheatre';
import type { TrainingAttempt } from '@/types/training';
import { trainingDeparture } from '@/lib/live/training-departure';

/** The same scoped deletion and native confirmation in the repetition and its history. */
export function TheatreDelete({
  theatre,
  attempt,
  title,
  lng,
  focusTarget,
  onRemoved,
  actions = [],
}: {
  theatre: TheatreController;
  attempt: Pick<TrainingAttempt, 'id' | 'revision'>;
  title: string;
  lng: Language;
  focusTarget?: RefObject<HTMLHeadingElement | null>;
  onRemoved?: () => void;
  actions?: RowAction[];
}) {
  const { t } = useTranslation(lng);
  const say = useTrainingWord();
  const { confirm, confirmDialog } = useConfirm();
  const asking = useRef(false);
  const busy = theatre.commands.status === 'busy';
  const remove = async () => {
    if (busy || asking.current) return;
    asking.current = true;
    try {
      const accepted = await confirm({
        title: t('theatre.delete_title', { title }),
        description: t(say('theatre.delete_notice')),
        confirmLabel: t('common.delete'),
      });
      if (!accepted) return;
      if (theatre.workspace.data?.unfinished_live?.attempt_id === attempt.id) {
        if (!(await trainingDeparture.close(theatre.ownerId))) return;
      }
      // Keep the revision that the confirmation described; never delete a changed record.
      const target = focusTarget?.current;
      if (await theatre.remove(attempt)) {
        target?.focus();
        onRemoved?.();
      }
    } finally {
      asking.current = false;
    }
  };
  return (
    <>
      <RowActions
        menuLabel={t('theatre.record_actions', { title })}
        actions={[
          ...actions,
          {
            key: 'delete',
            icon: Trash2,
            label: t('theatre.delete_record', { title }),
            menuText: t('common.delete'),
            tone: 'destructive',
            loading: busy,
            onSelect: () => {
              void remove();
            },
          },
        ]}
      />
      {confirmDialog}
    </>
  );
}
