/**
 * « Commence par ce qui te serait vraiment utile. » — three steps, each saying what it asks:
 * see (the film), try (the online demo, greyed while paused), install (at home). Then the door
 * to everything the home page no longer carries.
 */

import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { DemoCallToAction } from '@/components/demo/DemoCallToAction';
import { PresentationButton } from '@/components/landing/video/PresentationButton';
import { ArrowRight } from '@/lib/icons';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

import { InstallButton } from './InstallButton';

export async function StartSection({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);
  const lang = lng as Language;

  const steps = [
    {
      key: 'see',
      action: <PresentationButton label={t('landing.home.hero.film')} look="outline" />,
    },
    {
      key: 'try',
      action: (
        <DemoCallToAction
          href={buildLocalizedPath('/demo', lang)}
          label={t('landing.home.hero.cta_demo')}
          pausedLabel={t('landing.home.hero.cta_paused')}
        />
      ),
    },
    {
      key: 'install',
      action: <InstallButton label={t('landing.home.hero.cta_install')} />,
    },
  ];

  return (
    <section
      aria-labelledby="start-title"
      className="landing-section border-t border-border/60 py-16 sm:py-24"
    >
      <div className="mx-auto w-full max-w-7xl gutter-page">
        <h2
          id="start-title"
          className="text-center text-3xl font-extrabold tracking-tight text-balance mobile:text-4xl"
        >
          {t('landing.home.start.title')}
        </h2>
        <ol className="mt-10 grid gap-4 md:grid-cols-3">
          {steps.map(({ key, action }) => (
            <li
              key={key}
              className="flex flex-col items-center gap-4 rounded-2xl border border-border bg-card/70 p-6 text-center"
            >
              <div>
                <h3 className="text-lg font-semibold">{t(`landing.home.start.${key}.title`)}</h3>
                <p className="mt-1 text-sm leading-6 text-muted-foreground">
                  {t(`landing.home.start.${key}.body`)}
                </p>
              </div>
              <div className="mt-auto">{action}</div>
            </li>
          ))}
        </ol>
        <div className="mt-8 flex justify-center">
          <a
            href={buildLocalizedPath('/presentation', lang)}
            className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-semibold text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {t('landing.home.start.presentation')}
            <ArrowRight className="size-4" aria-hidden="true" />
          </a>
        </div>
      </div>
    </section>
  );
}
