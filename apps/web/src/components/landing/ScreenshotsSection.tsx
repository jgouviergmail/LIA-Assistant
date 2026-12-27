'use client';

import { useTranslation } from 'react-i18next';
import { LandingCarousel, type CarouselSlide } from './LandingCarousel';
import { APPLICATION_VIEWS, MONITORING_VIEWS } from '@/lib/landing/captures';
import { captureImage } from '@/lib/landing/capture-images';

/**
 * Real application and Grafana views with fictional data.
 * Each campaign records its own provenance.
 * The shared carousel provides navigation and full-screen inspection; the
 * views and their static variants are declared in `lib/landing/captures.ts`,
 * the files each one draws are named by `lib/landing/capture-images.ts`.
 */
export function ScreenshotsSection({ monitoring = false }: { monitoring?: boolean }) {
  const { t } = useTranslation();

  const views = monitoring ? MONITORING_VIEWS : APPLICATION_VIEWS;
  const slides: CarouselSlide[] = views.map(item => {
    const label = t(`landing.screenshots.proof.${item.key}`);
    const image = captureImage(item);
    return {
      key: item.key,
      src: image.src,
      label,
      caption: label,
      aspectRatio: image.width && image.height ? image.width / image.height : undefined,
      variants: {
        src: image.stageSrc,
        srcSet: image.srcSet,
        thumbSrc: image.thumbSrc,
      },
    };
  });

  return (
    <LandingCarousel
      slides={slides}
      variant="application"
      uniformFrame
      label={t(monitoring ? 'landing.platform.dashboard_title' : 'landing.gallery.tab_screens')}
      zoomable
    />
  );
}
