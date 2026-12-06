'use client';

/**
 * The tasks screen's reads and acts (ADR-369, Task 6.2).
 *
 * Two cursor listings (`useWorkbenchPage`): the account's lists, and the tasks
 * of the list asked for — the settings' default when none is, else the first
 * (the address names a list once the person picks one). Every act goes through
 * `useApiMutation`:
 *
 * - a completion shows AT ONCE and is rolled back when the provider refuses it
 *   (the error is rethrown so the screen says why); a task whose completion is
 *   still on its way takes no second one, whether it was ticked in a list, in
 *   a view across the lists or in its detail;
 * - a new task or list carries the key of its submission (the caller keeps it
 *   until the act is done, so a second click is told, never sent twice), and
 *   the listing is re-read in place — the provider decides where it goes;
 * - a removed task or list leaves the listing, one already gone too; a task
 *   that had subtasks on screen re-reads the list, since the provider decides
 *   what becomes of them.
 */
import { useCallback, useRef, useState } from 'react';

import { useApiMutation } from '@/hooks/useApiMutation';
import { useWorkbenchItem, type WorkbenchItemState } from '@/hooks/useWorkbenchItem';
import { useWorkbenchPage, type WorkbenchPageState } from '@/hooks/useWorkbenchPage';
import { workbenchRefusal } from '@/lib/workbench/errors';
import type {
  ViewTask,
  ViewTasks,
  WorkbenchTask,
  WorkbenchTaskImportance,
  WorkbenchTaskList,
  WorkbenchTaskRepeat,
  WorkbenchTaskView,
} from '@/lib/workbench/types';

const LISTS_PATH = '/workbench/tasks/lists';
const TASKS_PATH = '/workbench/tasks';
const VIEW_PATH = '/workbench/tasks/view';
const NO_PARAMS = {};

/** A task to create in the open list (`schemas/tasks.NewTask`). */
export interface NewTaskBody {
  title: string;
  notes?: string;
  /** The day it is due, `YYYY-MM-DD`. */
  due?: string;
  /** The task it is a subtask of (Google only). */
  parent?: string;
  /** Another list than the one open, where LIA read that one was named. */
  list_id?: string;
  /** How much it matters (To Do only). */
  importance?: WorkbenchTaskImportance;
  /** When it reminds, an instant (To Do only). */
  reminder?: string;
  /** How it repeats from its due day (To Do only). */
  repeat?: WorkbenchTaskRepeat;
  /** One key per submission, kept by the caller until the act is done. */
  idempotency_key: string;
}

/** What changes on a task: a field left out is kept; `due: null` removes the date. */
export interface TaskChangeBody {
  title?: string;
  notes?: string;
  due?: string | null;
  completed?: boolean;
  importance?: WorkbenchTaskImportance;
  /** An instant; null removes the reminder. */
  reminder?: string | null;
  /** null removes the repetition. */
  repeat?: WorkbenchTaskRepeat | null;
}

type NewTaskRequest = NewTaskBody & { list_id: string };
type TaskChangeRequest = TaskChangeBody & { list_id: string; task_id: string };
interface NewListRequest {
  title: string;
  idempotency_key: string;
}

export interface WorkbenchTasksState {
  /** The open list: the one asked for, the default, the first; null while there is none. */
  listId: string | null;
  lists: WorkbenchPageState<WorkbenchTaskList>;
  tasks: WorkbenchPageState<WorkbenchTask>;
  /** Tasks whose completion is on its way (their checkbox takes no second one). */
  pending: ReadonlySet<string>;
  setCompleted: (task: WorkbenchTask, completed: boolean) => Promise<void>;
  /**
   * Marks a task of any list done or not, as a view shows it.
   *
   * @returns Whether it was sent: not while a completion of the same task is on its way.
   */
  setViewTaskCompleted: (task: ViewTask, completed: boolean) => Promise<boolean>;
  saveTask: (task: WorkbenchTask, change: TaskChangeBody) => Promise<void>;
  /** Makes a task; resolves the task made (undefined when no list is open). */
  addTask: (body: NewTaskBody) => Promise<WorkbenchTask | undefined>;
  removeTask: (task: WorkbenchTask) => Promise<void>;
  /** Deletes a task of any list, as a view shows it; the view reads again after it. */
  removeViewTask: (task: ViewTask) => Promise<void>;
  addList: (title: string, idempotencyKey: string) => Promise<WorkbenchTaskList | undefined>;
  removeList: (list: WorkbenchTaskList) => Promise<void>;
}

/**
 * @param view - The view on screen, in the place of a list; null reads nothing.
 * @param showCompleted - Whether its done tasks are read too: the screen's one switch.
 * @returns What every list holds for it, read by its name and re-read in place.
 */
export function useWorkbenchTaskView(
  view: WorkbenchTaskView | null,
  showCompleted: boolean
): WorkbenchItemState<ViewTasks> {
  return useWorkbenchItem<ViewTasks>(view ? VIEW_PATH : null, {
    view: view ?? undefined,
    show_completed: showCompleted,
  });
}

/** The provider no longer has it: for a removal, that is the removal done. */
function isGone(error: unknown): boolean {
  return workbenchRefusal(error)?.key === 'workbench.errors.item_gone';
}

/** A second submission of one key: the first's outcome is told, the list re-read. */
function isReplay(error: unknown): boolean {
  return workbenchRefusal(error)?.key.startsWith('workbench.errors.already_submitted') ?? false;
}

/**
 * @param requested - The list the address names; null opens the default one.
 * @param showCompleted - Whether completed tasks are listed too.
 * @param readsTasks - A list is on screen; a view reads what it gathers itself.
 * @returns The open list, the two listings and the screen's acts.
 */
export function useWorkbenchTasks(
  requested: string | null,
  showCompleted: boolean,
  readsTasks = true
): WorkbenchTasksState {
  const lists = useWorkbenchPage<WorkbenchTaskList>(LISTS_PATH, NO_PARAMS);
  const listId =
    requested ?? (lists.items.find(list => list.default) ?? lists.items[0])?.id ?? null;
  const tasks = useWorkbenchPage<WorkbenchTask>(listId && readsTasks ? TASKS_PATH : null, {
    list_id: listId ?? undefined,
    show_completed: showCompleted,
  });
  const { items: shownTasks, replaceItem: replaceTask, refresh: rereadTasks } = tasks;
  const { replaceItem: replaceList, refresh: rereadLists } = lists;
  const { mutate: postTask } = useApiMutation<NewTaskRequest, WorkbenchTask>({
    method: 'POST',
    componentName: 'WorkbenchTasks',
  });
  const { mutate: postList } = useApiMutation<NewListRequest, WorkbenchTaskList>({
    method: 'POST',
    componentName: 'WorkbenchTasks',
  });
  const { mutate: patchTask } = useApiMutation<TaskChangeRequest, WorkbenchTask>({
    method: 'PATCH',
    componentName: 'WorkbenchTasks',
  });
  const { mutate: remove } = useApiMutation<undefined, void>({
    method: 'DELETE',
    componentName: 'WorkbenchTasks',
  });
  // Set synchronously: a second click lands before the render that shows the first.
  const inFlight = useRef(new Set<string>());
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());

  const settle = useCallback((id: string, busy: boolean) => {
    if (busy) inFlight.current.add(id);
    else inFlight.current.delete(id);
    setPending(new Set(inFlight.current));
  }, []);

  const setCompleted = useCallback(
    async (task: WorkbenchTask, completed: boolean) => {
      if (!listId || inFlight.current.has(task.id)) return;
      settle(task.id, true);
      replaceTask(task.id, { ...task, completed });
      try {
        const saved = await patchTask(TASKS_PATH, { list_id: listId, task_id: task.id, completed });
        if (saved) replaceTask(task.id, saved);
      } catch (error: unknown) {
        replaceTask(task.id, task);
        throw error;
      } finally {
        settle(task.id, false);
      }
    },
    [listId, patchTask, replaceTask, settle]
  );

  const setViewTaskCompleted = useCallback(
    async (task: ViewTask, completed: boolean) => {
      if (inFlight.current.has(task.id)) return false;
      settle(task.id, true);
      try {
        const saved = await patchTask(TASKS_PATH, {
          list_id: task.list_id,
          task_id: task.id,
          completed,
        });
        // The task may be open beside the view: its detail reads the list's own page.
        if (saved && task.list_id === listId) replaceTask(task.id, saved);
        return true;
      } finally {
        settle(task.id, false);
      }
    },
    [patchTask, listId, replaceTask, settle]
  );

  const saveTask = useCallback(
    async (task: WorkbenchTask, change: TaskChangeBody) => {
      if (!listId) return;
      const saved = await patchTask(TASKS_PATH, { list_id: listId, task_id: task.id, ...change });
      if (saved) replaceTask(task.id, saved);
    },
    [listId, patchTask, replaceTask]
  );

  const addTask = useCallback(
    async (body: NewTaskBody) => {
      if (!listId) return undefined;
      let created: WorkbenchTask | undefined;
      try {
        // After the spread: a body naming no list carries the key, empty, and must not erase it.
        created = await postTask(TASKS_PATH, { ...body, list_id: body.list_id ?? listId });
      } catch (error: unknown) {
        if (isReplay(error)) void rereadTasks();
        throw error;
      }
      await rereadTasks();
      return created;
    },
    [listId, postTask, rereadTasks]
  );

  const removeTask = useCallback(
    async (task: WorkbenchTask) => {
      if (!listId) return;
      const hadSubtasks = shownTasks.some(item => item.parent === task.id);
      try {
        await remove(TASKS_PATH, undefined, { params: { list_id: listId, task_id: task.id } });
      } catch (error: unknown) {
        if (!isGone(error)) throw error;
      }
      replaceTask(task.id, null);
      if (hadSubtasks) await rereadTasks();
    },
    [listId, remove, replaceTask, rereadTasks, shownTasks]
  );

  const removeViewTask = useCallback(
    async (task: ViewTask) => {
      try {
        await remove(TASKS_PATH, undefined, {
          params: { list_id: task.list_id, task_id: task.id },
        });
      } catch (error: unknown) {
        if (!isGone(error)) throw error;
      }
      // The task may be open beside the view: its detail reads the list's own page.
      if (task.list_id === listId) replaceTask(task.id, null);
    },
    [listId, remove, replaceTask]
  );

  const addList = useCallback(
    async (title: string, idempotencyKey: string) => {
      try {
        const created = await postList(LISTS_PATH, { title, idempotency_key: idempotencyKey });
        await rereadLists();
        return created;
      } catch (error: unknown) {
        if (isReplay(error)) void rereadLists();
        throw error;
      }
    },
    [postList, rereadLists]
  );

  const removeList = useCallback(
    async (list: WorkbenchTaskList) => {
      try {
        await remove(LISTS_PATH, undefined, { params: { list_id: list.id } });
      } catch (error: unknown) {
        if (!isGone(error)) throw error;
      }
      replaceList(list.id, null);
    },
    [remove, replaceList]
  );

  return {
    listId,
    lists,
    tasks,
    pending,
    setCompleted,
    setViewTaskCompleted,
    saveTask,
    addTask,
    removeTask,
    removeViewTask,
    addList,
    removeList,
  };
}
