'use client';

/**
 * TaskRowMenu — a task row's « ⋮ » on a phone (owner request 2026-12-05: « ajouter le menu
 * d'actions … donnant accès aux actions sur la tâche »).
 *
 * It holds what the task's detail bar does — mark it done or reopen it, delete it, take it to
 * LIA — so a phone reaches them without opening the task. From `sm` up the row draws nothing:
 * there the detail is one press away and, from `lg`, opens beside the list. The delete is also
 * the row's slide (`SwipeRow`), and asks first as the detail's does.
 */
import { Check, RotateCcw, Trash2 } from '@/lib/icons';

import { AssistStars } from '@/components/selection-assist/AssistStars';
import { RowActions } from '@/components/ui/row-actions';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';

/** What a task's row offers beyond its tick: its « ⋮ » on a phone, and its slide. */
export interface TaskRowActs<T> {
  /** Deletes it, asked first; settles once it went, or did not. */
  remove: (task: T) => Promise<unknown>;
  /** Takes it to LIA. */
  ask: (task: T) => void;
}

export interface TaskRowMenuProps {
  lng: Language;
  /** The task's title as the row shows it: the menu is named after it. */
  title: string;
  /** Whether it shows done: the first act reopens it. */
  done: boolean;
  /** Its completion is on its way: the act waits, as the checkbox does. */
  busy: boolean;
  onToggle: () => void;
  onDelete: () => void;
  onAsk: () => void;
}

export function TaskRowMenu({
  lng,
  title,
  done,
  busy,
  onToggle,
  onDelete,
  onAsk,
}: TaskRowMenuProps) {
  const { t } = useTranslation(lng);
  return (
    <RowActions
      phoneOnly
      // `-my-2` keeps a 40 px trigger from heightening a one-line row.
      className="-my-2"
      menuLabel={t('workbench.tasks.row_actions', { title })}
      actions={[
        {
          key: 'completion',
          label: t(done ? 'workbench.tasks.reopen_action' : 'workbench.tasks.mark_done'),
          icon: done ? RotateCcw : Check,
          loading: busy,
          onSelect: onToggle,
        },
        {
          key: 'delete',
          label: t('common.delete'),
          icon: Trash2,
          tone: 'destructive',
          onSelect: onDelete,
        },
        { key: 'ask', label: t('workbench.ask.label'), icon: AssistStars, onSelect: onAsk },
      ]}
    />
  );
}
