import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { TrainingFeedback } from '@/types/training';
import { TheatreFeedbackReport } from '../TheatreFeedbackReport';

vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, unknown>) =>
      vars && 'count' in vars ? `${key}:${String(vars.count)}` : key,
  }),
}));
afterEach(cleanup);

function feedback(omitted?: number): TrainingFeedback {
  return {
    execution_id: 'x1',
    created_at: '2026-11-25T10:00:00Z',
    evidence_ids: ['p4', 'p5', 'p6'],
    evidence_revision: 7,
    policy_version: 'v1',
    slot: 'theatre_feedback',
    feedback: {
      overall_assessment: 'A clear limit.',
      observations: [],
      alternative: 'I can offer next week.',
      next_goal: 'Offer one feasible alternative.',
    },
    ...(omitted ? { omitted_turns: omitted } : {}),
  };
}

describe('TheatreFeedbackReport', () => {
  it('says how many earliest turns the coach could not read, and nothing when it read them all', () => {
    const { rerender } = render(
      <TheatreFeedbackReport record={feedback(3)} lng="en" timezone="Europe/Rome" />
    );
    expect(screen.getByText('theatre.window.review:3')).toBeInTheDocument();
    rerender(<TheatreFeedbackReport record={feedback()} lng="en" timezone="Europe/Rome" />);
    expect(screen.queryByText(/theatre\.window\.review/)).toBeNull();
  });
});
