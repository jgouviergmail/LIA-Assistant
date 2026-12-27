'use client';

import { useState, type ReactNode } from 'react';
import { useAuth } from '@/hooks/useAuth';
import { type Language } from '@/i18n/settings';
import { FAQContent } from './FAQContent';
import { OnboardingTour } from '@/components/onboarding';

interface FAQPageClientProps {
  lng: Language;
  /** The door to the user guide, drawn by the server. */
  guide: ReactNode;
}

/**
 * Client wrapper for FAQ page that handles onboarding tutorial display.
 * Shows "Show welcome" button if user has completed onboarding.
 */
export function FAQPageClient({ lng, guide }: FAQPageClientProps) {
  const { user } = useAuth();
  const [showOnboarding, setShowOnboarding] = useState(false);

  // Only show the welcome button if user has completed onboarding
  const showWelcomeButton = user?.onboarding_completed === true;

  const handleShowWelcome = () => {
    setShowOnboarding(true);
  };

  const handleOnboardingComplete = () => {
    setShowOnboarding(false);
  };

  return (
    <>
      <FAQContent
        lng={lng}
        onShowWelcome={handleShowWelcome}
        showWelcomeButton={showWelcomeButton}
        guide={guide}
      />

      {/* The guided tour, replayed on demand. */}
      {showOnboarding && (
        <OnboardingTour lng={lng} open={showOnboarding} onComplete={handleOnboardingComplete} />
      )}
    </>
  );
}
