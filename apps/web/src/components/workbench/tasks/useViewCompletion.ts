'use client';

/**
 * A completion ticked in a view across the lists (ADR-369, owner 2026-12-02).
 *
 * It shows AT ONCE, in the task's place — ticked or not, struck through or not — and is held until
 * the view's re-read lands: that read moves the task among what is done, back among what is to
 * do, or out of a view that hides what is done. A re-read another tick replaced ends with that
 * one (`useWorkbenchItem`), so a tick is never drawn back meanwhile. Refused, it is taken back and
 * said in the refusal's own words. A task whose completion is on its way, here, in its list or in
 * its detail, takes no second one (the screen's one guard, `useWorkbenchTasks`).
 */
import { useCallback, useRef, useState } from 'react';

import type { WorkbenchItemState } from '@/hooks/useWorkbenchItem';
import type { WorkbenchTasksState } from '@/hooks/useWorkbenchTasks';
import { viewTaskKey } from '@/lib/workbench/tasks';
import type { ViewTask, ViewTasks } from '@/lib/workbench/types';

export interface ViewCompletion {
  /** The completions ticked and not yet read back, by `viewTaskKey`. */
  marks: ReadonlyMap<string, boolean>;
  /** Whether a task's completion is on its way: its checkbox takes no second one. */
  busy: (task: ViewTask) => boolean;
  /** Marks a task done, or not done. */
  toggle: (task: ViewTask, completed: boolean) => void;
}

export interface ViewCompletionOptions {
  state: Pick<WorkbenchTasksState, 'pending' | 'setViewTaskCompleted'>;
  /** The view's read: it reads again once the provider took the completion. */
  viewRead: Pick<WorkbenchItemState<ViewTasks>, 'refresh'>;
  /** Says a refusal. */
  tell: (error: unknown) => void;
}

/**
 * @param options - The screen's acts, the view's read, and how a refusal is said.
 * @returns The completions on their way, and how a task is ticked.
 */
export function useViewCompletion({
  state,
  viewRead,
  tell,
}: ViewCompletionOptions): ViewCompletion {
  const { pending, setViewTaskCompleted } = state;
  const { refresh } = viewRead;
  // Set synchronously: a second tick lands before the render that shows the first.
  const held = useRef(new Map<string, boolean>());
  const [marks, setMarks] = useState<ReadonlyMap<string, boolean>>(() => new Map());

  const hold = useCallback((key: string, completed: boolean | null) => {
    if (completed === null) held.current.delete(key);
    else held.current.set(key, completed);
    setMarks(new Map(held.current));
  }, []);

  const toggle = useCallback(
    (task: ViewTask, completed: boolean) => {
      const key = viewTaskKey(task);
      if (held.current.has(key)) return;
      hold(key, completed);
      void (async () => {
        try {
          // Not sent while the task's completion is on its way elsewhere: nothing to read again.
          if (await setViewTaskCompleted(task, completed)) await refresh();
        } catch (error: unknown) {
          tell(error);
        } finally {
          hold(key, null);
        }
      })();
    },
    [hold, refresh, setViewTaskCompleted, tell]
  );

  const busy = useCallback(
    (task: ViewTask) => marks.has(viewTaskKey(task)) || pending.has(task.id),
    [marks, pending]
  );

  return { marks, busy, toggle };
}
