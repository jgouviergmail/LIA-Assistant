import { type Metadata } from 'next';
import { initI18next, validateLanguage } from '@/i18n';
import { SoftwareApplicationJsonLd } from '@/components/seo/JsonLd';
import { AuthRedirect } from '@/components/landing/AuthRedirect';
import { TrackView } from '@/components/telemetry/TelemetryBootstrap';
import { LandingHeader } from '@/components/landing/LandingHeader';
import { LandingFooter } from '@/components/landing/LandingFooter';
import { LandingEyes } from '@/components/landing/LandingEyes';
import { ScopedTranslations } from '@/components/ScopedTranslations';
import { LandingVideoSection } from '@/components/landing/video/LandingVideoSection';
import { AttentionBackdrop } from '@/components/landing/cosmic/AttentionBackdrop';
import { CosmicBackdrop } from '@/components/landing/cosmic/CosmicBackdrop';
import { HOME_DAYS_ANCHOR, HOME_HERO_ID, HomeHero } from '@/components/landing/home/HomeHero';
import { DaySection } from '@/components/landing/home/DaySection';
import { WhySection } from '@/components/landing/home/WhySection';
import { CapabilityBento } from '@/components/landing/home/CapabilityBento';
import { DuelSection } from '@/components/landing/home/DuelSection';
import { HomeQuestions } from '@/components/landing/home/HomeQuestions';
import { StartSection } from '@/components/landing/home/StartSection';
import { MovedAnchors } from '@/components/landing/home/MovedAnchors';
import { DemoAvailabilityProvider } from '@/hooks/useDemoAvailability';
import { publicPageMetadata } from '@/lib/public-page-metadata';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import type { Language } from '@/i18n/settings';

interface HomePageProps {
  params: Promise<{ lng: string }>;
}

export async function generateMetadata({ params }: HomePageProps): Promise<Metadata> {
  const { lng: lngParam } = await params;
  const lng = validateLanguage(lngParam);
  const { t } = await initI18next(lng);

  return publicPageMetadata(
    lng,
    '/',
    t('landing.home_meta.title'),
    t('landing.home_meta.description')
  );
}

/**
 * The short home page (owner's direction of 2026-12-19): the hero and the film it kept, then the
 * answers to « what for, for whom, how is it different, how does it work », and the three ways
 * in — see, try, install. Everything the long page carried lives on `/presentation`, where the
 * old anchors lead (`MovedAnchors`).
 */
export default async function HomePage({ params }: HomePageProps) {
  const { lng: lngParam } = await params;
  const lng = validateLanguage(lngParam);
  const { t } = await initI18next(lng);
  const lang = lng as Language;

  return (
    <>
      {/* SEO: SoftwareApplication structured data */}
      <SoftwareApplicationJsonLd
        lng={lng}
        title={t('landing.home_meta.title')}
        description={t('landing.home_meta.description')}
      />

      {/* Redirect authenticated users to dashboard */}
      <AuthRedirect lng={lng} />

      {/* Product funnel (ADR-178 Phase 4, anonymous allowed) — inert unless enabled */}
      <TrackView event="landing_view" />

      <MovedAnchors
        presentationHref={buildLocalizedPath('/presentation', lang)}
        changelogHref={buildLocalizedPath('/changelog', lang)}
      />

      {/* The film's dialog is the one client reader of a route-scoped landing subtree here;
          every other text is rendered on the server and handed to its island. */}
      <ScopedTranslations lng={lng} scopes={['landing.presentation']}>
        {/* One read of the demonstrator for both ways in (the hero and « Commencer »). */}
        <DemoAvailabilityProvider>
          <div className="landing-page cosmos cosmos-attention cosmos-home">
            <CosmicBackdrop />
            <AttentionBackdrop />

            <a
              href={`#${HOME_DAYS_ANCHOR}`}
              className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-[100] focus:px-4 focus:py-2 focus:bg-primary focus:text-primary-foreground focus:rounded-md"
            >
              {t('landing.presentation_page.skip')}
            </a>

            <LandingHeader lng={lng} />

            <main>
              <HomeHero lng={lng} />
              {/* Operator-hosted video (ADR-330): mounts only when the running server names a
                media directory — nothing of it is in the build. */}
              <LandingVideoSection lng={lng} />
              <DaySection lng={lng} />
              <WhySection lng={lng} />
              <CapabilityBento lng={lng} />
              <DuelSection lng={lng} />
              <HomeQuestions lng={lng} />
              <StartSection lng={lng} />
            </main>

            <LandingFooter lng={lng} />

            {/* One BIP at a time: the hero draws it large, the floating one takes over past it. */}
            <LandingEyes afterId={HOME_HERO_ID} />
          </div>
        </DemoAvailabilityProvider>
      </ScopedTranslations>
    </>
  );
}
