import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/lib/api-client';
import en from '../../../../locales/en/translation.json';
import { TrainingCommandStatus } from '../TrainingCommandStatus';

// The keys the real catalogue holds exist; the sentence shown is the key itself.
const known = new Set(Object.keys(en.theatre.errors).map(code => `theatre.errors.${code}`));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { exists: (key: string) => known.has(key) },
  }),
}));
afterEach(cleanup);

function refused(detail: unknown) {
  return {
    status: 'refused' as const,
    error: new ApiError('HTTP 409', 409, { detail }),
    run: vi.fn(),
    retry: vi.fn(),
  };
}

describe('a refused training command', () => {
  it('says the refusal the training door names, in its own words', () => {
    // `domains/training/errors.refuse` answers `detail: { error_code }`.
    render(
      <TrainingCommandStatus
        commands={refused({ error_code: 'training_revision_conflict' })}
        lng="en"
      />
    );

    expect(screen.getByRole('alert')).toHaveTextContent(
      'theatre.errors.training_revision_conflict'
    );
  });

  it('keeps the general sentence for a refusal with no words of its own', () => {
    render(
      <TrainingCommandStatus commands={refused({ error_code: 'training_unheard_of' })} lng="en" />
    );
    expect(screen.getByRole('alert')).toHaveTextContent('theatre.refused');
    cleanup();

    render(<TrainingCommandStatus commands={refused('Conflict')} lng="en" />);
    expect(screen.getByRole('alert')).toHaveTextContent('theatre.refused');
  });
});
