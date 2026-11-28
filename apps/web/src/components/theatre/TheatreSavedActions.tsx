'use client';

import { useRef } from 'react';
import { Trash2 } from '@/lib/icons';
import { RowActions, type RowAction } from '@/components/ui/row-actions';
import { useConfirm } from '@/components/ui/use-confirm';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TrainingOutcomesController } from '@/hooks/useTrainingOutcomes';

/** Deleting a retained copy never deletes its source repetition or an adopted mailbox draft. */
export function TheatreSavedActions({
  identity,
  revision,
  title,
  outcomes,
  lng,
  actions = [],
  onRemoved,
}: {
  identity: string;
  revision: number;
  title: string;
  outcomes: TrainingOutcomesController;
  lng: Language;
  actions?: RowAction[];
  onRemoved?: () => void;
}) {
  const { t } = useTranslation(lng);
  const { confirm, confirmDialog } = useConfirm();
  const asking = useRef(false);
  const busy = outcomes.commands.status === 'busy' || outcomes.commands.status === 'uncertain';
  const remove = async () => {
    if (busy || asking.current) return;
    asking.current = true;
    try {
      if (
        !(await confirm({
          title: t('theatre.delete_title', { title }),
          description: t('theatre.saved.delete_hint'),
          confirmLabel: t('common.delete'),
        }))
      )
        return;
      if (await outcomes.remove(identity, revision)) onRemoved?.();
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
            key: 'delete_saved',
            icon: Trash2,
            label: t('theatre.saved.delete'),
            menuText: t('common.delete'),
            tone: 'destructive',
            loading: outcomes.commands.status === 'busy',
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
