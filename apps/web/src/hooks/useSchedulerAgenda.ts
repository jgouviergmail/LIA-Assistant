/**
 * The jobs' agenda the scheduler's leader publishes (ADR-046 amendment
 * 2026-12-04). Superuser-only: the section reading it lives in the
 * administration tab, which the settings shell already gates.
 */

import { useApiQuery, type UseApiQueryResult } from '@/hooks/useApiQuery';
import type { SchedulerAgendaResponse } from '@/lib/scheduler-agenda';

/** Every background job, its cadence and its next run, as the leader published them. */
export function useSchedulerAgenda(): UseApiQueryResult<SchedulerAgendaResponse> {
  return useApiQuery<SchedulerAgendaResponse>('/admin/scheduler/agenda', {
    componentName: 'AdminSchedulerAgendaSection',
  });
}
