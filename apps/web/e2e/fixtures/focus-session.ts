/** Synthetic clock and private workspace for both native presentation hosts. */
import type { FocusInterval, FocusWorkspace } from '../../src/types/focus';
import { suiteIso } from './clock';

export const intervalId = '00000000-0000-4000-8000-0000000000f1';

export function focusWorkspace(bounds: Partial<FocusWorkspace['bounds']> = {}): FocusWorkspace {
  return {
    server_now: suiteIso(),
    can_create: true,
    can_coach: true,
    current: null,
    history_total: 0,
    history_offset: 0,
    history_limit: 20,
    intervals: [],
    outcomes: [],
    attempts: [],
    bounds: {
      duration_min: 300,
      duration_max: 5400,
      duration_default: 1500,
      coach_input_chars: 4000,
      coach_wait_seconds: 80,
      resume_seconds: 86400,
      intention_chars: 500,
      note_chars: 1000,
      saved_max: 200,
      poll_seconds: 15,
      ...bounds,
    },
  };
}

export function activeFocusInterval(now: number): FocusInterval {
  return {
    duration: { elapsed_seconds: 300, planned_seconds: 1500 },
    created_at: new Date(now - 300000).toISOString(),
    saved: false,
    session: { id: intervalId, title: 'Write the project introduction' },
    id: intervalId,
    revision: 2,
    phase: 'active',
    reason: null,
    duration_seconds: 1500,
    started_at: new Date(now - 300000).toISOString(),
    deadline_at: new Date(now + 1200000).toISOString(),
    paused_at: null,
    ended_at: null,
    expires_at: new Date(now + 86400000).toISOString(),
    ticket_id: null,
    content: {
      intention: 'Write the project introduction',
      recap: '',
      next_step: '',
      self_report: 'unset',
    },
  };
}
