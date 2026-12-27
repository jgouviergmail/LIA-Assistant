import { type Metadata } from 'next';
import { initI18next, validateLanguage } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { BreadcrumbJsonLd } from '@/components/seo/JsonLd';
import { Button } from '@/components/ui/button';
import { LandingHeader } from '@/components/landing/LandingHeader';
import { LandingFooter } from '@/components/landing/LandingFooter';
import { CosmicBackdrop } from '@/components/landing/cosmic/CosmicBackdrop';
import { CosmosDarkFirst } from '@/components/landing/cosmic/CosmosDarkFirst';
import { CosmosThemeDefault } from '@/components/landing/cosmic/CosmosThemeDefault';
import { DemoAccessHero } from '@/components/landing/demo-access/DemoAccessHero';
import { DemoAccessViewed } from '@/components/landing/demo-access/DemoAccessViewed';
import {
  DemoCaptureMosaic,
  type MosaicCapture,
} from '@/components/landing/demo-access/DemoCaptureMosaic';
import { DemoOpenButton } from '@/components/landing/demo-access/DemoOpenButton';
import { DEMO_CAPTURES } from '@/components/landing/demo-access/demo-captures';
import { InstallButton } from '@/components/landing/home/InstallButton';
import { DemoAvailabilityProvider } from '@/hooks/useDemoAvailability';
import { ArrowRight } from '@/lib/icons';
import { APPLICATION_VIEWS } from '@/lib/landing/captures';
import { captureImage } from '@/lib/landing/capture-images';
import { publicPageMetadata } from '@/lib/public-page-metadata';
import { getSiteOrigin, localizedUrl } from '@/lib/site-origin';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

/**
 * The demonstrator's access page (owner's direction of 2026-12-20): what the demo is and what to
 * know before going in, the screens a visitor can try there (only those the demonstrator offers),
 * and what comes after it. The guided missions this page used to carry are gone (decision 3 of
 * the home page redesign); the page reads the demonstrator ONCE for its four consumers.
 */
interface DemoPageProps {
  params: Promise<{ lng: string }>;
}

const ACCESS = 'showroom.access';

export async function generateMetadata({ params }: DemoPageProps): Promise<Metadata> {
  const { lng: lngParam } = await params;
  const lng = validateLanguage(lngParam);
  const { t } = await initI18next(lng);

  return publicPageMetadata(
    lng,
    '/demo',
    t(`${ACCESS}.meta_title`),
    t(`${ACCESS}.meta_description`)
  );
}

export default async function DemoPage({ params }: DemoPageProps) {
  const { lng: lngParam } = await params;
  const lng = validateLanguage(lngParam);
  const { t } = await initI18next(lng);
  const lang = lng as Language;

  // Every screen with its caption and its files, prepared here: the island only filters.
  const captures: MosaicCapture[] = DEMO_CAPTURES.flatMap(({ view, requires }) => {
    const capture = APPLICATION_VIEWS.find(candidate => candidate.key === view);
    if (!capture) return [];
    const label = t(`landing.screenshots.proof.${view}`);
    return [
      {
        key: view,
        requires,
        label,
        name: t(`${ACCESS}.mosaic.enlarge`, { label }),
        ...captureImage(capture),
      },
    ];
  });

  return (
    <>
      <BreadcrumbJsonLd
        items={[
          { name: 'LIA', url: localizedUrl(getSiteOrigin(), '/', lng) },
          { name: t(`${ACCESS}.title`), url: localizedUrl(getSiteOrigin(), '/demo', lng) },
        ]}
      />
      <DemoAvailabilityProvider>
        <div className="landing-page cosmos">
          <CosmosDarkFirst />
          <CosmicBackdrop />
          <CosmosThemeDefault />
          {/* Product funnel: the page's view, credential-less, once. */}
          <DemoAccessViewed />

          <LandingHeader lng={lng} />

          <main>
            <DemoAccessHero lng={lng} />

            <section
              id="demo-screens"
              aria-labelledby="demo-screens-title"
              className="landing-section relative z-10 mx-auto w-full max-w-6xl gutter-page py-16"
            >
              <h2
                id="demo-screens-title"
                className="text-3xl mobile:text-4xl font-extrabold tracking-tight"
              >
                {t(`${ACCESS}.mosaic.title`)}
              </h2>
              <p className="mt-4 leading-7 whitespace-pre-line text-pretty text-muted-foreground">
                {t(`${ACCESS}.mosaic.lede`)}
              </p>
              <div className="mt-10">
                <DemoCaptureMosaic captures={captures} />
              </div>
            </section>

            <section
              aria-labelledby="demo-after-title"
              className="landing-section relative z-10 mx-auto w-full max-w-6xl gutter-page pt-8 pb-24"
            >
              <div className="flex flex-col gap-6 rounded-surface border bg-card/60 p-6 sm:p-10">
                <h2
                  id="demo-after-title"
                  className="text-3xl mobile:text-4xl font-extrabold tracking-tight"
                >
                  {t(`${ACCESS}.after.title`)}
                </h2>
                <p className="leading-7 whitespace-pre-line text-pretty text-muted-foreground">
                  {t(`${ACCESS}.after.lede`)}
                </p>
                <div className="flex flex-wrap items-start gap-3">
                  <DemoOpenButton
                    label={t(`${ACCESS}.open`)}
                    pausedLabel={t(`${ACCESS}.paused`)}
                    newTabLabel={t(`${ACCESS}.new_tab`)}
                  />
                  <InstallButton label={t('landing.nav.install')} />
                  <Button asChild size="lg" variant="ghost" className="gap-2">
                    <a href={buildLocalizedPath('/presentation', lang)}>
                      {t(`${ACCESS}.after.presentation`)}
                      <ArrowRight className="size-5" aria-hidden="true" />
                    </a>
                  </Button>
                </div>
              </div>
            </section>
          </main>

          <LandingFooter lng={lng} />
        </div>
      </DemoAvailabilityProvider>
    </>
  );
}
