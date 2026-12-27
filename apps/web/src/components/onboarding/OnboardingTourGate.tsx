'use client';

/**
 * The door of the guided tour: loaded apart, inside a boundary of its own.
 *
 * Only a new account, or a replay from the help page, pays for the tour. A file
 * loaded apart can fail to arrive (a deployment between two loads, a network
 * cut), and a lazy component that does not load throws to the nearest
 * boundary: the dashboard's, which would open LIA on an error page for a new
 * account. Here the tour shows nothing instead and the page stands; the account
 * is still not onboarded, so the tour is offered again at the next load.
 */
import dynamic from 'next/dynamic';

import { FeatureErrorBoundary } from '@/components/errors/FeatureErrorBoundary';

import type { OnboardingTourProps } from './OnboardingTour';

const LazyTour = dynamic(() => import('./OnboardingTour').then(module => module.OnboardingTour), {
  ssr: false,
});

export function OnboardingTourGate(props: OnboardingTourProps) {
  return (
    // A fragment, not `null`: the boundary reads `null` as « no fallback » and draws its card.
    <FeatureErrorBoundary feature="onboarding-tour" fallback={<></>}>
      <LazyTour {...props} />
    </FeatureErrorBoundary>
  );
}
