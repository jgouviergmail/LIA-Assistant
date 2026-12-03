/**
 * A view across the lists (ADR-369, owner 2026-12-02): the « Completed » switch stands in every
 * view as it does in a list, what is done stands apart, last and ticked, the figure counts only
 * what is left to do, the timeline ends with what has no day, a tick shows at once in its place
 * and takes no second one while on its way, and the keyboard stays on the task it ticked
 * wherever the view's next read puts it.
 */

import { createRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { emulateChromeBlur } from '@/__tests__/chrome-focus';
import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { WorkbenchItemState } from '@/hooks/useWorkbenchItem';
import { viewTaskKey } from '@/lib/workbench/tasks';
import type { ViewTask, ViewTasks } from '@/lib/workbench/types';

/** Says the figures and the titles a sentence carries, so a test can read them. */
function translate(key: string, values?: { count?: number; title?: string }): string {
  if (values?.count !== undefined) return `${key}:${values.count}`;
  if (values?.title !== undefined) return `${key}:${values.title}`;
  return key;
}

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: translate, i18n: { language: 'en', changeLanguage: vi.fn() } }),
}));

import { TaskViewPane, type TaskViewPaneProps } from '../TaskViewPane';

const TODAY = '2026-11-10';

function row(id: string, due: string | null, completed = false): ViewTask {
  return { id, list_id: 'l1', title: `Task ${id}`, due, completed };
}

function readOf(...tasks: ViewTask[]): WorkbenchItemState<ViewTasks> {
  return {
    item: { tasks, truncated: false, failed: [] },
    loading: false,
    refreshing: false,
    error: null,
    refresh: vi.fn(async () => undefined),
    setItem: vi.fn(),
  };
}

function props(overrides: Partial<TaskViewPaneProps> = {}): TaskViewPaneProps {
  return {
    lng: 'en',
    view: 'all',
    read: readOf(),
    lists: [{ id: 'l1', title: 'Home', default: false }],
    today: TODAY,
    open: null,
    hrefOf: task => `/en/dashboard/tools/tasks?view=all&list=${task.list_id}&task=${task.id}`,
    showCompleted: false,
    onShowCompleted: vi.fn(),
    completion: { marks: new Map(), busy: () => false, toggle: vi.fn() },
    linkRef: vi.fn(),
    headingRef: createRef(),
    ...overrides,
  };
}

const checkbox = (name: string) => screen.getByRole('checkbox', { name });

let restoreBlur: (() => void) | null = null;
afterEach(() => {
  restoreBlur?.();
  restoreBlur = null;
});

describe('TaskViewPane — the « Completed » switch', () => {
  it.each(['timeline', 'today', 'overdue', 'upcoming', 'all'] as const)(
    'stands in « %s », and asks for the done tasks when switched on',
    async view => {
      const onShowCompleted = vi.fn();
      const { user } = renderWithProviders(<TaskViewPane {...props({ view, onShowCompleted })} />);

      const toggle = screen.getByRole('switch', { name: 'workbench.tasks.show_completed' });
      expect(toggle).toHaveAttribute('aria-checked', 'false');
      await user.click(toggle);

      expect(onShowCompleted).toHaveBeenCalledWith(true);
    }
  );

  it('says it is on when the done tasks are shown', () => {
    renderWithProviders(<TaskViewPane {...props({ showCompleted: true })} />);

    expect(screen.getByRole('switch', { name: 'workbench.tasks.show_completed' })).toHaveAttribute(
      'aria-checked',
      'true'
    );
  });
});

describe('TaskViewPane — what is done', () => {
  it('stands last, under its own title, each task ticked so as to reopen it', () => {
    renderWithProviders(
      <TaskViewPane
        {...props({
          showCompleted: true,
          read: readOf(row('d1', '2026-11-12', true), row('o1', null), row('d2', null, true)),
        })}
      />
    );

    const done = screen.getByRole('region', { name: /workbench\.tasks\.stretch_done/ });
    expect(
      within(done)
        .getAllByRole('link')
        .map(link => link.textContent)
    ).toEqual([expect.stringContaining('Task d1'), expect.stringContaining('Task d2')]);
    expect(
      within(done).getByRole('checkbox', { name: 'workbench.tasks.reopen:Task d1' })
    ).toBeChecked();
    expect(checkbox('workbench.tasks.complete:Task o1')).not.toBeChecked();
    // What is still to do comes first, the done ones after it.
    const links = screen.getAllByRole('link').map(link => link.textContent ?? '');
    expect(links.findIndex(text => text.includes('Task o1'))).toBe(0);
  });

  it('counts only what is still to do', () => {
    renderWithProviders(
      <TaskViewPane
        {...props({
          showCompleted: true,
          read: readOf(row('o1', null), row('o2', TODAY), row('d1', null, true)),
        })}
      />
    );

    expect(screen.getByText('workbench.tasks.to_do:2')).toBeInTheDocument();
  });

  it('shows a task ticked a moment ago done at once, in its place, until the view reads again', () => {
    const read = readOf(row('o1', null), row('o2', null));
    renderWithProviders(
      <TaskViewPane
        {...props({
          read,
          completion: {
            marks: new Map([[viewTaskKey(row('o1', null)), true]]),
            busy: task => task.id === 'o1',
            toggle: vi.fn(),
          },
        })}
      />
    );

    const box = checkbox('workbench.tasks.reopen:Task o1');
    expect(box).toBeChecked();
    expect(box).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByText('Task o1')).toHaveClass('line-through');
    // Still where the read put it: what is done stands apart only once read so.
    expect(screen.queryByRole('region', { name: /workbench\.tasks\.stretch_done/ })).toBeNull();
    expect(screen.getAllByRole('checkbox')[0]).toBe(box);
    expect(screen.getByText('workbench.tasks.to_do:1')).toBeInTheDocument();
  });

  it('draws a view holding only done tasks, with nothing left to do', () => {
    renderWithProviders(
      <TaskViewPane {...props({ showCompleted: true, read: readOf(row('d1', null, true)) })} />
    );

    expect(screen.queryByText('workbench.tasks.view_empty.all')).toBeNull();
    expect(screen.getByText('Task d1')).toBeInTheDocument();
    expect(screen.getByText('workbench.tasks.to_do:0')).toBeInTheDocument();
  });

  it('says a view holding nothing at all', () => {
    renderWithProviders(<TaskViewPane {...props({ view: 'upcoming', showCompleted: true })} />);

    expect(screen.getByText('workbench.tasks.view_empty.upcoming')).toBeInTheDocument();
  });
});

describe('TaskViewPane — ticking', () => {
  it('completes what is to do and reopens what is done', async () => {
    const toggle = vi.fn();
    const open = row('o1', null);
    const done = row('d1', null, true);
    const { user } = renderWithProviders(
      <TaskViewPane
        {...props({
          showCompleted: true,
          read: readOf(open, done),
          completion: { marks: new Map(), busy: () => false, toggle },
        })}
      />
    );

    await user.click(checkbox('workbench.tasks.complete:Task o1'));
    await user.click(checkbox('workbench.tasks.reopen:Task d1'));

    expect(toggle.mock.calls).toEqual([
      [open, true],
      [done, false],
    ]);
  });

  it('takes no second tick while a completion is on its way, and keeps the keyboard', async () => {
    const toggle = vi.fn();
    const { user } = renderWithProviders(
      <TaskViewPane
        {...props({
          read: readOf(row('o1', null)),
          completion: { marks: new Map(), busy: () => true, toggle },
        })}
      />
    );
    const box = checkbox('workbench.tasks.complete:Task o1');

    await user.click(box);

    expect(box).toHaveAttribute('aria-disabled', 'true');
    expect(box).not.toBeDisabled();
    expect(toggle).not.toHaveBeenCalled();
  });

  it('draws a done task as done: struck through, never late', () => {
    renderWithProviders(
      <TaskViewPane
        {...props({ showCompleted: true, read: readOf(row('d1', '2026-11-01', true)) })}
      />
    );

    const link = screen.getByRole('link', { name: /Task d1/ });
    expect(within(link).getByText('Task d1')).toHaveClass('line-through');
    expect(within(link).queryByText('workbench.tasks.overdue')).toBeNull();
  });
});

describe('TaskViewPane — the timeline', () => {
  it('cuts what is to do into late, today, ahead and undated, then what is done', () => {
    renderWithProviders(
      <TaskViewPane
        {...props({
          view: 'timeline',
          showCompleted: true,
          read: readOf(
            row('late', '2026-11-01'),
            row('now', TODAY),
            row('far', '2031-05-01'),
            row('done', '2026-11-01', true),
            row('someday', null)
          ),
        })}
      />
    );

    expect(
      screen.getAllByRole('heading', { level: 3 }).map(heading => heading.textContent)
    ).toEqual([
      expect.stringContaining('workbench.tasks.views.overdue'),
      expect.stringContaining('workbench.tasks.views.today'),
      expect.stringContaining('workbench.tasks.views.upcoming'),
      expect.stringContaining('workbench.tasks.stretch_undated'),
      expect.stringContaining('workbench.tasks.stretch_done'),
    ]);
    const undated = screen.getByRole('region', { name: /workbench\.tasks\.stretch_undated/ });
    expect(within(undated).getByText('Task someday')).toBeInTheDocument();
    const late = screen.getByRole('region', { name: /workbench\.tasks\.views\.overdue/ });
    expect(within(late).queryByText('Task done')).toBeNull();
  });
});

describe('TaskViewPane — the keyboard', () => {
  const ticked = (task: ViewTask) => ({
    marks: new Map([[viewTaskKey(task), true]]),
    busy: () => true,
    toggle: vi.fn(),
  });

  it('keeps the box it ticked, in its place, while the completion is on its way', () => {
    restoreBlur = emulateChromeBlur();
    const task = row('o1', null);
    const base = props({ read: readOf(task, row('o2', null)) });
    const { rerender } = renderWithProviders(<TaskViewPane {...base} />);
    const box = checkbox('workbench.tasks.complete:Task o1');
    box.focus();

    act(() => {
      rerender(<TaskViewPane {...base} completion={ticked(task)} />);
    });

    expect(box).toHaveFocus();
    expect(box).toBeChecked();
  });

  it('stays on the task it ticked once the view reads it among the done ones', async () => {
    restoreBlur = emulateChromeBlur();
    const task = row('o1', null);
    const base = props({ showCompleted: true, read: readOf(task, row('o2', null)) });
    const { rerender } = renderWithProviders(<TaskViewPane {...base} completion={ticked(task)} />);
    checkbox('workbench.tasks.reopen:Task o1').focus();

    act(() => {
      rerender(<TaskViewPane {...base} read={readOf(row('o2', null), row('o1', null, true))} />);
    });

    const done = screen.getByRole('region', { name: /workbench\.tasks\.stretch_done/ });
    await waitFor(() =>
      expect(
        within(done).getByRole('checkbox', { name: 'workbench.tasks.reopen:Task o1' })
      ).toHaveFocus()
    );
  });

  it('goes to the next task when the one it ticked leaves a view that hides what is done', async () => {
    restoreBlur = emulateChromeBlur();
    const task = row('o1', null);
    const base = props({ read: readOf(task, row('o2', null)) });
    const { rerender } = renderWithProviders(<TaskViewPane {...base} completion={ticked(task)} />);
    checkbox('workbench.tasks.reopen:Task o1').focus();

    act(() => {
      rerender(<TaskViewPane {...base} read={readOf(row('o2', null))} />);
    });

    await waitFor(() => expect(checkbox('workbench.tasks.complete:Task o2')).toHaveFocus());
  });

  it('goes to the view’s title when the last task it held leaves', async () => {
    restoreBlur = emulateChromeBlur();
    const task = row('o1', null);
    const headingRef = createRef<HTMLHeadingElement>();
    const base = props({ read: readOf(task), headingRef });
    const { rerender } = renderWithProviders(<TaskViewPane {...base} completion={ticked(task)} />);
    checkbox('workbench.tasks.reopen:Task o1').focus();

    act(() => {
      rerender(<TaskViewPane {...base} read={readOf()} />);
    });

    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'workbench.tasks.views.all' })).toHaveFocus()
    );
  });
});
