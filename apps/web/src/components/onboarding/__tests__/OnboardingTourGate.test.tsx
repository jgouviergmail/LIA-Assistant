/**
 * OnboardingTourGate — the tour is loaded apart, so it can fail to arrive: a
 * deployment between two loads, a network cut. A lazy component that does not
 * load throws to the nearest boundary; without one of its own, that boundary is
 * the dashboard's, and a new account would open LIA on an error page.
 */
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { OnboardingTourGate } from '../OnboardingTourGate';

const loggerError = vi.hoisted(() => vi.fn());
vi.mock('@/lib/logger', () => ({
  logger: { error: loggerError, warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

// Under vitest `next/dynamic` resolves to the Pages Router's implementation, which keeps a
// failed load to itself. The application is built with the App Router's
// (`next/dist/build/create-compiler-aliases.js`): a `React.lazy` that throws what its loader
// rejects. The test runs the one production runs.
vi.mock('next/dynamic', async () => {
  const appDynamic = await import('next/dist/shared/lib/app-dynamic');
  return { default: appDynamic.default };
});

// The tour's own file never arrives.
vi.mock('../OnboardingTour', () => {
  throw new Error('chunk');
});

describe('a tour that does not load', () => {
  let consoleError: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    loggerError.mockClear();
    // React reports what a boundary caught: expected here, kept out of the output.
    consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => consoleError.mockRestore());

  it('shows nothing, says so in the logs, and leaves the page standing', async () => {
    render(
      <>
        <p>the page behind</p>
        <OnboardingTourGate lng="fr" open onComplete={vi.fn()} />
      </>
    );

    await waitFor(() => expect(loggerError).toHaveBeenCalled());
    expect(loggerError.mock.calls[0][0]).toContain('onboarding-tour');
    expect(screen.getByText('the page behind')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    // Nothing of the boundary's own card either: a tour that is absent asks for no retry.
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});
