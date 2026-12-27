/**
 * The home page's first screen (owner's direction of 2026-12-19): what LIA is, in one title and
 * one sentence, BIP above it, and the ways in — the demo (greyed while paused), the installation
 * and the film. The texts are rendered here, on the server, and handed to the living part.
 */

import { initI18next } from '@/i18n';
import type { Language } from '@/i18n/settings';
import { GithubIcon } from '@/components/icons/GithubIcon';
import { InstagramIcon } from '@/components/icons/InstagramIcon';
import { DemoCallToAction } from '@/components/demo/DemoCallToAction';
import { PresentationButton } from '@/components/landing/video/PresentationButton';
import { LIA_INSTAGRAM_URL } from '@/components/landing/constants';
import { ChevronDown } from '@/lib/icons';
import { APP_VERSION } from '@/lib/version';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';

import { HeroStage, type HeroWord } from './HeroStage';
import { InstallButton } from './InstallButton';

const GITHUB_REPO_URL = 'https://github.com/jgouviergmail/LIA-Assistant';

/** The hero's id: the floating BIP waits until it has left the screen. */
export const HOME_HERO_ID = 'home-hero';

/** The id of the section the scroll hint leads to (the replayed days). */
export const HOME_DAYS_ANCHOR = 'everyday';

export async function HomeHero({ lng }: { lng: Language | string }) {
  const { t } = await initI18next(lng);
  const lang = lng as Language;

  const words: HeroWord[] = [
    { text: t('landing.home.hero.word_people'), expression: 'tender' },
    { text: t('landing.home.hero.word_promises'), expression: 'attentive' },
    { text: t('landing.home.hero.word_projects'), expression: 'thinking' },
    { text: t('landing.home.hero.word_day'), expression: 'joy' },
  ];

  return (
    <section id={HOME_HERO_ID} className="relative flex min-h-screen items-center overflow-clip">
      <div className="relative z-10 mx-auto w-full max-w-7xl gutter-page pt-24 pb-24 text-center lg:pt-28">
        <HeroStage
          kicker={t('landing.home.hero.kicker')}
          words={words}
          lines={[t('landing.home.hero.line_keep'), t('landing.home.hero.line_hand')]}
          a11yTitle={t('landing.home.hero.title_a11y')}
        />

        {/* One sentence per line (owner, 2026-12-20): the breaks are in the text. */}
        <p className="cosmos-rise mt-5 text-base leading-7 whitespace-pre-line text-pretty text-foreground/90 mobile:text-lg">
          {t('landing.home.hero.lede')}
        </p>

        <div className="cosmos-rise mt-7 flex flex-col justify-center gap-3 sm:flex-row sm:flex-wrap">
          <DemoCallToAction
            href={buildLocalizedPath('/demo', lang)}
            label={t('landing.home.hero.cta_demo')}
            pausedLabel={t('landing.home.hero.cta_paused')}
          />
          <InstallButton label={t('landing.home.hero.cta_install')} />
        </div>

        <div className="cosmos-rise mt-3 flex justify-center">
          <PresentationButton label={t('landing.home.hero.film')} look="quiet" />
        </div>

        <div className="cosmos-rise mt-6 flex flex-wrap items-center justify-center gap-3 text-xs text-muted-foreground">
          <a
            href={GITHUB_REPO_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 hover:text-foreground"
          >
            <GithubIcon className="size-3.5" />
            {t('landing.hero.badge_opensource')}
          </a>
          <a
            href={LIA_INSTAGRAM_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 hover:text-foreground"
          >
            <InstagramIcon className="size-3.5" />
            {t('landing.hero.badge_instagram')}
          </a>
          <span>v{APP_VERSION}</span>
        </div>
      </div>

      <a
        href={`#${HOME_DAYS_ANCHOR}`}
        className="absolute bottom-6 left-1/2 flex min-h-11 -translate-x-1/2 flex-col items-center gap-2 rounded-md px-3 text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="text-xs">{t('landing.home.hero.scroll_hint')}</span>
        <ChevronDown className="size-5 animate-bounce-scroll" aria-hidden="true" />
      </a>
    </section>
  );
}
