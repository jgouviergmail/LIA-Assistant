'use client';

/**
 * The acts of the tasks screen that ask first or tell after (ADR-369, lot 9): a question before
 * what cannot be brought back, and a toast for how it went.
 */
import { toast } from 'sonner';

import type { UseConfirmReturn } from '@/components/ui/use-confirm';
import type { WorkbenchTaskActs } from '@/hooks/useWorkbenchTaskActs';
import type { WorkbenchTasksState } from '@/hooks/useWorkbenchTasks';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { ViewTask, WorkbenchTask, WorkbenchTaskList } from '@/lib/workbench/types';

import type { TaskSelection } from './useTaskSelection';

export interface TaskDoorsOptions {
  lng: Language;
  acts: WorkbenchTaskActs;
  state: WorkbenchTasksState;
  selection: TaskSelection;
  openList: WorkbenchTaskList | null;
  confirm: UseConfirmReturn['confirm'];
  /** Says a refusal. */
  tell: (error: unknown) => void;
  /** Runs an act and says its refusal, then rethrows it. */
  act: (run: () => Promise<unknown>) => Promise<void>;
  onListGone: () => void;
  onTaskGone: () => void;
  /** Whether a task is the one open: its row's delete closes it. */
  isOpen: (task: WorkbenchTask | ViewTask) => boolean;
  /**
   * A row's delete took a task the view beside may show: it reads again. Awaited, so a slid row
   * leaves with the read that takes it away, never comes back for a moment before it.
   */
  onRowGone: () => Promise<unknown>;
}

export interface TaskDoors {
  deleteList: () => Promise<void>;
  clearDone: () => Promise<void>;
  removeSelected: () => Promise<void>;
  moveOpen: (task: WorkbenchTask, destination: string) => Promise<void>;
  /** A list's row deleted (its « ⋮ », its slide), asked first as the detail asks. */
  removeTask: (task: WorkbenchTask) => Promise<void>;
  /** A view's row deleted, in its own list, asked first. */
  removeViewTask: (task: ViewTask) => Promise<void>;
}

export function useTaskDoors({
  lng,
  acts,
  state,
  selection,
  openList,
  confirm,
  tell,
  act,
  onListGone,
  onTaskGone,
  isOpen,
  onRowGone,
}: TaskDoorsOptions): TaskDoors {
  const { t } = useTranslation(lng);
  /** A row's delete: the question the detail asks, then the act; the open task closes. */
  const removeRow = async <T extends WorkbenchTask | ViewTask>(
    task: T,
    run: (task: T) => Promise<void>
  ) => {
    const confirmed = await confirm({
      title: t('workbench.tasks.delete_task_title', {
        title: task.title || t('workbench.tasks.untitled'),
      }),
      description: t('workbench.tasks.delete_task_description'),
      confirmLabel: t('common.delete'),
    });
    if (!confirmed) return;
    try {
      await act(() => run(task));
    } catch {
      // Said by `act`; the row stays.
      return;
    }
    if (isOpen(task)) onTaskGone();
    else await onRowGone().catch(() => undefined);
  };
  return {
    deleteList: async () => {
      if (!openList) return;
      const confirmed = await confirm({
        title: t('workbench.tasks.delete_list_title', { name: openList.title }),
        description: t('workbench.tasks.delete_list_description'),
        confirmLabel: t('common.delete'),
      });
      if (!confirmed) return;
      try {
        await act(() => state.removeList(openList));
        onListGone();
      } catch {
        // Said by `act`; the list stays open.
      }
    },
    clearDone: async () => {
      const confirmed = await confirm({
        title: t('workbench.tasks.clear_completed_title'),
        description: t('workbench.tasks.clear_completed_description'),
        confirmLabel: t('common.delete'),
      });
      if (!confirmed) return;
      try {
        const cleared = await acts.clearCompleted();
        if (cleared) {
          const said = cleared.remaining
            ? 'workbench.tasks.cleared_more'
            : 'workbench.tasks.cleared';
          toast.success(t(said, { count: cleared.deleted }));
        }
      } catch (error: unknown) {
        tell(error);
      }
    },
    removeSelected: async () => {
      const confirmed = await confirm({
        title: t('workbench.tasks.delete_selection_title', { count: selection.selected.size }),
        description: t('workbench.tasks.delete_task_description'),
        confirmLabel: t('common.delete'),
      });
      if (confirmed) await selection.remove();
    },
    moveOpen: async (task, destination) => {
      try {
        const outcome = await acts.move([task.id], destination);
        selection.report(outcome);
        if (outcome.done.includes(task.id)) onTaskGone();
      } catch (error: unknown) {
        tell(error);
      }
    },
    removeTask: task => removeRow(task, state.removeTask),
    removeViewTask: task => removeRow(task, state.removeViewTask),
  };
}
