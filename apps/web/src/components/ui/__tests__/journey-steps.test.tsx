import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { JourneySteps } from '../journey-steps';

describe('JourneySteps', () => {
  it('announces one current stage and follows the activity into its review', () => {
    const steps = ['Prepare', 'Practise', 'Review'] as const;
    const { rerender } = render(<JourneySteps label="Rehearsal" steps={steps} current={1} />);
    const list = screen.getByRole('list', { name: 'Rehearsal' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(3);
    expect(list.querySelector('[aria-current="step"]')).toHaveTextContent('Practise');
    rerender(<JourneySteps label="Rehearsal" steps={steps} current={2} />);
    expect(list.querySelectorAll('[aria-current="step"]')).toHaveLength(1);
    expect(list.querySelector('[aria-current="step"]')).toHaveTextContent('Review');
  });
});
