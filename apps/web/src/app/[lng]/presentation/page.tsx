import { type Metadata } from 'next';
import { initI18next, validateLanguage } from '@/i18n';
import { BreadcrumbJsonLd } from '@/components/seo/JsonLd';
import { AuthRedirect } from '@/components/landing/AuthRedirect';
import { LandingHeader } from '@/components/landing/LandingHeader';
import { EditorialChapters } from '@/components/landing/editorial/EditorialChapters';
import { PromiseSection } from '@/components/landing/editorial/PromiseSection';
import { PositioningSection } from '@/components/landing/editorial/PositioningSection';
import { ArgumentsSection } from '@/components/landing/editorial/ArgumentsSection';
import { ComparisonSection } from '@/components/landing/comparison/ComparisonSection';
import { IntegrationsSection } from '@/components/landing/integrations/IntegrationsSection';
import { ScopedTranslations } from '@/components/ScopedTranslations';
import { HOME_TRANSLATION_SCOPES } from '@/i18n/scoped-translations';
import { PersonalContextSection } from '@/components/landing/editorial/PersonalContextSection';
import { PlatformSection } from '@/components/landing/editorial/PlatformSection';
import { BasicsBand } from '@/components/landing/editorial/BasicsBand';
import { TransparencySection } from '@/components/landing/editorial/TransparencySection';
import { GallerySection } from '@/components/landing/editorial/GallerySection';
import { ChapterRail } from '@/components/landing/editorial/ChapterRail';
import { TechSection } from '@/components/landing/TechSection';
import { BlogPreviewSection } from '@/components/landing/BlogPreviewSection';
import { ChangelogSection } from '@/components/landing/ChangelogSection';
import { LandingFooter } from '@/components/landing/LandingFooter';
import { LandingEyes } from '@/components/landing/LandingEyes';
import { AttentionBackdrop } from '@/components/landing/cosmic/AttentionBackdrop';
import { CosmicBackdrop } from '@/components/landing/cosmic/CosmicBackdrop';
import { CosmosDay } from '@/components/landing/cosmic/CosmosDay';
import { CosmosFinale } from '@/components/landing/cosmic/CosmosFinale';
import { GhostWord } from '@/components/landing/cosmic/GhostWord';
import { ScrollScrub } from '@/components/landing/cosmic/ScrollScrub';
import { publicPageMetadata } from '@/lib/public-page-metadata';
import { getSiteOrigin, localizedUrl } from '@/lib/site-origin';

interface PresentationPageProps {
  params: Promise<{ lng: string }>;
}

export async function generateMetadata({ params }: PresentationPageProps): Promise<Metadata> {
  const { lng: lngParam } = await params;
  const lng = validateLanguage(lngParam);
  const { t } = await initI18next(lng);

  return publicPageMetadata(
    lng,
    '/presentation',
    t('landing.presentation_page.meta_title'),
    t('landing.presentation_page.meta_description')
  );
}

/**
 * LIA in full: every section the home page carried before it became a short answer to « what
 * is LIA, for whom, how is it different » (owner, 2026-12-19). The sections move here as they
 * were, in their order, with the chapter rail and the scroll choreography; the home keeps the
 * hero and the film.
 */
export default async function PresentationPage({ params }: PresentationPageProps) {
  const { lng: lngParam } = await params;
  const lng = validateLanguage(lngParam);
  const { t } = await initI18next(lng);

  return (
    <>
      <BreadcrumbJsonLd
        items={[
          { name: 'LIA', url: localizedUrl(getSiteOrigin(), '/', lng) },
          {
            name: t('landing.presentation_page.title'),
            url: localizedUrl(getSiteOrigin(), '/presentation', lng),
          },
        ]}
      />

      {/* Redirect authenticated users to dashboard, as on the home page. */}
      <AuthRedirect lng={lng} />

      <ScopedTranslations lng={lng} scopes={HOME_TRANSLATION_SCOPES}>
        <div className="landing-page cosmos cosmos-attention cosmos-home">
          <CosmicBackdrop />
          <AttentionBackdrop />

          <a
            href="#positioning"
            className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-[100] focus:px-4 focus:py-2 focus:bg-primary focus:text-primary-foreground focus:rounded-md"
          >
            {t('landing.presentation_page.skip')}
          </a>

          <LandingHeader lng={lng} current="presentation" />
          <ChapterRail />

          <main>
            <header className="landing-section relative z-10 mx-auto w-full max-w-7xl gutter-page pt-28 pb-6 text-center">
              <h1 className="text-3xl mobile:text-4xl font-extrabold tracking-tight">
                {t('landing.presentation_page.title')}
              </h1>
              <p className="mt-4 leading-7 text-muted-foreground">
                {t('landing.presentation_page.lede')}
              </p>
            </header>
            <PositioningSection lng={lng} />
            <ArgumentsSection lng={lng} />
            <ComparisonSection lng={lng} />
            <IntegrationsSection lng={lng} />
            <GallerySection />
            <PromiseSection lng={lng} />
            <PersonalContextSection lng={lng} />
            <EditorialChapters lng={lng} ghosts />
            <BasicsBand lng={lng} />
            <TransparencySection
              lng={lng}
              ghost={<GhostWord wordKey="landing.cosmos.ghost.transparency" direction={1} />}
            />
            <CosmosDay />
            <PlatformSection lng={lng} />
            <TechSection lng={lng} />
            <ChangelogSection lng={lng} />
            <BlogPreviewSection lng={lng} />
            <CosmosFinale lng={lng} />
          </main>

          <ScrollScrub targetId="transparency" />
          <ScrollScrub targetId="gallery" />
          <ScrollScrub targetId="changelog" />

          <LandingFooter lng={lng} />
          <LandingEyes />
        </div>
      </ScopedTranslations>
    </>
  );
}
