'use client';

import { useTranslation } from 'react-i18next';
import type { RoutineDiscussion } from '@/hooks/useScheduledActions';
import { MessagesSquare } from '@/lib/icons';
import { routineDiscussionLabel } from '@/lib/routine-discussion';

/**
 * Where a routine runs, on its card and in the hub's list (ADR-378 amendment
 * 2026-12-18): the side discussion's current name, or the one it is created —
 * or recreated — under at its next run. Nothing for Main, the default every
 * routine ran in before it could name another: said on every card it would
 * only lengthen them.
 *
 * A long name wraps; it is never cut.
 */
export function RoutineDiscussionLine({
  discussion,
}: {
  discussion: RoutineDiscussion | undefined;
}) {
  const { t } = useTranslation();
  const label = routineDiscussionLabel(discussion, t);
  if (label === null) return null;
  return (
    <p className="flex min-w-0 items-center gap-1 text-xs text-muted-foreground">
      <MessagesSquare className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span className="sr-only">{`${t('scheduled_actions.discussion.label')} `}</span>
      <span className="min-w-0 [overflow-wrap:anywhere]">{label}</span>
    </p>
  );
}
