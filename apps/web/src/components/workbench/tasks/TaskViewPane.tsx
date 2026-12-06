'use client';

/**
 * TaskViewPane — what every list holds, gathered: for today, overdue or every day ahead, every
 * task in time order (« All », one titled stretch each, what has no day last), or every task as
 * one list (« All tasks ») (ADR-369, lot 9; owner, 2026-11-10 and 2026-12-02).
 *
 * The « Completed » switch stands here as in a list (one switch for the whole screen): on, what
 * is done joins the view in a stretch of its own, last — a done task is never late, today's or
 * coming up —, ticked so as to reopen it. A row names its list in a badge, its day against the
 * account's today, and opens the task BESIDE the view, which stays on screen. A tick shows at
 * once, in its place; the view's next read moves the task among what is done, back among what
 * is to do, or takes it away, and the keyboard stays with it wherever it goes, or moves to the
 * next one when it leaves. The number counts what is left to do as the view shows it and is
 * exact or absent (ADR-185): a list read in part or not at all takes it away and says so.
 */
import {
  CalendarCheck,
  CalendarClock,
  CalendarOff,
  CheckCheck,
  ListChecks,
  TriangleAlert,
  type LucideIcon,
} from '@/lib/icons';
import Link from 'next/link';
import { useId, useRef, type RefObject } from 'react';

import { Checkbox } from '@/components/ui/checkbox';
import { EmptyState } from '@/components/ui/empty-state';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { SwipeRow } from '@/components/ui/swipe-row';
import { focusKeyProps, useFocusKeeper } from '@/hooks/useFocusKeeper';
import type { WorkbenchItemState } from '@/hooks/useWorkbenchItem';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';
import {
  dueTone,
  leftToDo,
  markedDone,
  splitDone,
  timelineSections,
  viewTaskKey,
  type TimelinePart,
} from '@/lib/workbench/tasks';
import type {
  ViewTask,
  ViewTasks,
  WorkbenchTaskList,
  WorkbenchTaskView,
} from '@/lib/workbench/types';

import { CompletedSwitch } from './CompletedSwitch';
import { TaskDueChip } from './TaskDueChip';
import { TaskListBadge } from './TaskListBadge';
import { TaskRowMenu, type TaskRowActs } from './TaskRowMenu';
import type { ViewCompletion } from './useViewCompletion';

/** The task open beside the view: its id alone would name another list's task. */
export interface OpenViewTask {
  listId: string | null;
  taskId: string;
}

export interface TaskViewPaneProps {
  lng: Language;
  view: WorkbenchTaskView;
  read: WorkbenchItemState<ViewTasks>;
  lists: readonly WorkbenchTaskList[];
  /** Today in the account's zone (`dayIn`). */
  today: string;
  /** The task open beside the view, if any. */
  open: OpenViewTask | null;
  /** The link to a task, in its list, the view kept. */
  hrefOf: (task: ViewTask) => string;
  /** Whether the done tasks are shown: the screen's one switch. */
  showCompleted: boolean;
  onShowCompleted: (shown: boolean) => void;
  /** The completions ticked in the view and on their way. */
  completion: ViewCompletion;
  /** Hands each task's link to the screen, which gives it the focus back. */
  linkRef: (taskId: string, link: HTMLAnchorElement | null) => void;
  /** The view's title: what takes the focus back when the task that was open left the view. */
  headingRef: RefObject<HTMLHeadingElement | null>;
  /** What a row offers beyond its tick: its « ⋮ » on a phone, and its slide (2026-12-05). */
  acts?: TaskRowActs<ViewTask>;
}

/** A stretch a view draws under its own title: the timeline's, or what is done. */
type Stretch = TimelinePart | 'done';

const STRETCH_ICONS: Record<Stretch, LucideIcon> = {
  overdue: TriangleAlert,
  today: CalendarCheck,
  upcoming: CalendarClock,
  undated: CalendarOff,
  done: CheckCheck,
};

/** A stretch's title: the three named as the view that shows them alone. */
const STRETCH_TITLES: Record<Stretch, string> = {
  overdue: 'workbench.tasks.views.overdue',
  today: 'workbench.tasks.views.today',
  upcoming: 'workbench.tasks.views.upcoming',
  undated: 'workbench.tasks.stretch_undated',
  done: 'workbench.tasks.stretch_done',
};

export function TaskViewPane(props: TaskViewPaneProps) {
  const { lng, view, read, headingRef, showCompleted, onShowCompleted, completion } = props;
  const { t } = useTranslation(lng);
  const region = useRef<HTMLDivElement>(null);
  // A read moves a ticked row (into what is done, back) or takes it away: the keyboard follows.
  useFocusKeeper(region, { fallbacks: () => [headingRef.current] });
  const answer = read.item;
  const whole = answer !== undefined && !answer.truncated && answer.failed.length === 0;
  const left = answer ? leftToDo(answer.tasks, completion.marks) : 0;
  return (
    <>
      <div className="flex flex-wrap items-center gap-3 border-b px-4 py-3">
        <h2
          ref={headingRef}
          tabIndex={-1}
          className="min-w-0 flex-1 truncate rounded-sm text-base font-semibold text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {t(`workbench.tasks.views.${view}`)}
        </h2>
        {whole && (
          <span className="text-xs text-muted-foreground">
            {t('workbench.tasks.to_do', { count: left })}
          </span>
        )}
        <CompletedSwitch lng={lng} checked={showCompleted} onCheckedChange={onShowCompleted} />
      </div>
      <ViewBody {...props} whole={whole} region={region} />
    </>
  );
}

interface ViewBodyProps extends TaskViewPaneProps {
  whole: boolean;
  region: RefObject<HTMLDivElement | null>;
}

function ViewBody({ whole, region, ...props }: ViewBodyProps) {
  const { lng, view, read, today } = props;
  const { t } = useTranslation(lng);
  const answer = read.item;
  if (read.loading) {
    return (
      <div className="space-y-2 p-4">
        {[1, 2, 3].map(index => (
          <Skeleton key={index} className="h-10 w-full" />
        ))}
      </div>
    );
  }
  if (!answer) {
    return (
      <EmptyState
        description={t('workbench.tasks.failed')}
        action={{
          label: t('workbench.states.retry'),
          onClick: () => void read.refresh(),
          busy: read.refreshing,
        }}
      />
    );
  }
  // Where a task stands is the read's: a tick on its way changes how it shows, not where.
  const { toDo, done } = splitDone(answer.tasks);
  return (
    <div ref={region} className="min-h-0 flex-1 overflow-y-auto">
      {answer.tasks.length === 0 && (
        <EmptyState
          icon={view === 'all' ? ListChecks : CalendarCheck}
          title={t(`workbench.tasks.view_empty.${view}`)}
        />
      )}
      {view === 'timeline' ? (
        timelineSections(toDo, today).map(section => (
          <ViewStretch
            key={section.part}
            {...props}
            stretch={section.part}
            tasks={section.tasks}
            counted={whole}
          />
        ))
      ) : (
        <ViewRows {...props} tasks={toDo} />
      )}
      {done.length > 0 && <ViewStretch {...props} stretch="done" tasks={done} counted={false} />}
      {(answer.truncated || answer.failed.length > 0) && (
        <p role="status" className="px-4 pt-3 text-sm text-muted-foreground">
          {t('workbench.tasks.view_partial')}
          {/* Room on the right for the spinner its read shows. */}
          <RetryButton
            variant="link"
            size="sm"
            className="ml-2 h-auto p-0 pr-3"
            busy={read.refreshing}
            onRetry={() => void read.refresh()}
          >
            {t('workbench.states.retry')}
          </RetryButton>
        </p>
      )}
    </div>
  );
}

/** One stretch under its title: what is late, today's, ahead, undated, or what is done. */
function ViewStretch({
  stretch,
  tasks,
  counted,
  ...props
}: TaskViewPaneProps & { stretch: Stretch; tasks: readonly ViewTask[]; counted: boolean }) {
  const { t } = useTranslation(props.lng);
  const titleId = useId();
  const Icon = STRETCH_ICONS[stretch];
  return (
    <section aria-labelledby={titleId}>
      <h3
        id={titleId}
        className="flex items-center gap-2 border-b bg-muted/40 px-4 py-2 text-xs font-bold uppercase tracking-wider text-muted-foreground"
      >
        <Icon className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden="true" />
        <span>{t(STRETCH_TITLES[stretch])}</span>{' '}
        {counted && (
          <span className="font-normal normal-case tracking-normal">
            {t('workbench.tasks.to_do', { count: leftToDo(tasks, props.completion.marks) })}
          </span>
        )}
      </h3>
      <ViewRows {...props} tasks={tasks} />
    </section>
  );
}

function ViewRows({ tasks, ...props }: TaskViewPaneProps & { tasks: readonly ViewTask[] }) {
  const { lng, lists, today, open, hrefOf, completion, linkRef, acts } = props;
  if (tasks.length === 0) return null;
  return (
    <ul>
      {tasks.map(task => (
        <ViewRow
          key={viewTaskKey(task)}
          lng={lng}
          task={task}
          done={markedDone(task, completion.marks)}
          today={today}
          listName={lists.find(list => list.id === task.list_id)?.title}
          open={open !== null && open.taskId === task.id && open.listId === task.list_id}
          busy={completion.busy(task)}
          href={hrefOf(task)}
          onToggle={completion.toggle}
          linkRef={linkRef}
          acts={acts}
        />
      ))}
    </ul>
  );
}

interface ViewRowProps {
  lng: Language;
  task: ViewTask;
  /** Whether it shows done: as read, or as ticked a moment ago. */
  done: boolean;
  today: string;
  listName: string | undefined;
  open: boolean;
  /** Its completion is on its way: the box takes no second one, and keeps the keyboard. */
  busy: boolean;
  href: string;
  onToggle: (task: ViewTask, completed: boolean) => void;
  linkRef: (taskId: string, link: HTMLAnchorElement | null) => void;
  acts?: TaskRowActs<ViewTask>;
}

function ViewRow({
  lng,
  task,
  done,
  today,
  listName,
  open,
  busy,
  href,
  onToggle,
  linkRef,
  acts,
}: ViewRowProps) {
  const { t } = useTranslation(lng);
  const title = task.title || t('workbench.tasks.untitled');
  const key = viewTaskKey(task);
  return (
    <SwipeRow onSwipe={acts ? () => acts.remove(task) : null} surfaceClassName="bg-card">
      {/* The open task's tint lies on the line: the sliding surface under it stays opaque. */}
      <div className={cn('flex items-start gap-3 border-b px-4 py-2.5', open && 'bg-primary/10')}>
        <Checkbox
          {...focusKeyProps('tick', key)}
          className="mt-0.5"
          checked={done}
          aria-disabled={busy || undefined}
          aria-label={t(done ? 'workbench.tasks.reopen' : 'workbench.tasks.complete', { title })}
          onChange={event => {
            if (!busy) onToggle(task, event.currentTarget.checked);
          }}
        />
        <Link
          {...focusKeyProps('task', key)}
          ref={link => linkRef(task.id, link)}
          href={href}
          scroll={false}
          aria-current={open ? 'true' : undefined}
          className="min-w-0 flex-1 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <span
            className={cn(
              'block break-words text-sm',
              done ? 'text-muted-foreground line-through' : 'text-foreground'
            )}
          >
            {title}
          </span>
          {(task.due || listName) && (
            <span className="mt-1 flex flex-wrap items-center gap-2">
              {task.due && (
                <TaskDueChip
                  lng={lng}
                  due={task.due}
                  tone={dueTone({ due: task.due, completed: done }, today)}
                />
              )}
              {listName && (
                <TaskListBadge name={listName} label={t('workbench.tasks.list_label')} />
              )}
            </span>
          )}
        </Link>
        {acts && (
          <TaskRowMenu
            lng={lng}
            title={title}
            done={done}
            busy={busy}
            onToggle={() => {
              if (!busy) onToggle(task, !done);
            }}
            onDelete={() => void acts.remove(task)}
            onAsk={() => acts.ask(task)}
          />
        )}
      </div>
    </SwipeRow>
  );
}
