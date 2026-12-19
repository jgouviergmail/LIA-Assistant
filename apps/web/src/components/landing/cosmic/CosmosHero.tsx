/**
 * The centered homepage promise and its calls to action. The bricks and their
 * families live in the living map (`/maps`), not here (owner, 2026-11-15); the
 * scroll hint leads to the positioning that follows. The guided-demo link
 * retains its deployment switch.
 */

import Link from 'next/link';
import { initI18next } from '@/i18n';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { ChevronDown, PlayCircle, ShieldCheck, Users, MapPin } from '@/lib/icons';
import { GithubIcon } from '@/components/icons/GithubIcon';
import { InstagramIcon } from '@/components/icons/InstagramIcon';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import { getPublicShowroomVariant } from '@/lib/showroom-config';
import type { Language } from '@/i18n/settings';
import { APP_VERSION, LAST_UPDATED } from '@/lib/version';
import { PresentationButton } from '../video/PresentationButton';
import { LIA_INSTAGRAM_URL } from '../constants';

const HERO_DATE_LOCALES: Record<string, string> = {
  fr: 'fr-FR',
  en: 'en-US',
  de: 'de-DE',
  es: 'es-ES',
  it: 'it-IT',
  zh: 'zh-CN',
};

const GITHUB_REPO_URL = 'https://github.com/jgouviergmail/LIA-Assistant';

/** Orchestrated entrance delays (ms) — badges → title → copy → CTA → stats. */
// In their order on the page: the three proofs come before the calls to action (owner,
// 2026-12-05), so they rise first.
const RISE_DELAYS = {
  badges: 0,
  title: 120,
  lede: 450,
  trust: 650,
  cta: 780,
} as const;

/** Inline entrance delay — pair with the `cosmos-rise` class. */
function rise(delayMs: number): { style: React.CSSProperties } {
  return { style: { animationDelay: `${delayMs}ms` } };
}

interface CosmosHeroProps {
  lng: Language;
}

export async function CosmosHero({ lng }: CosmosHeroProps) {
  const { t } = await initI18next(lng);
  // The demo CTA exists ONLY when the guided mission is the /demo experience:
  // under `legacy` that page is a passive mockup, so advertising it as a demo
  // would overpromise. Build-time value — no runtime branch on the public page.
  const showsGuidedDemo = getPublicShowroomVariant() === 'guided';
  const demoHref = buildLocalizedPath('/demo', lng);

  // LAST_UPDATED is an editorial Paris wall-clock stamp, not a UTC instant.
  // Pin the formatter to UTC so SSR and hydration render the same date and hour.
  const formattedDate = new Date(`${LAST_UPDATED}Z`).toLocaleString(
    HERO_DATE_LOCALES[lng] || 'en-US',
    {
      timeZone: 'UTC',
      year: 'numeric',
      month: 'long',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }
  );

  const trustItems = [
    { icon: MapPin, label: t('landing.hero.proof_origin') },
    { icon: Users, label: t('landing.hero.proof_accounts') },
    { icon: ShieldCheck, label: t('landing.hero.proof_control') },
  ];

  return (
    <section className="relative min-h-screen flex items-center overflow-clip">
      <div className="relative z-10 mx-auto w-full max-w-7xl gutter-page pt-24 pb-24 lg:pt-28">
        <div className="flex min-w-0 flex-col items-center gap-6">
          <div className="w-full min-w-0 text-center">
            <div
              {...rise(RISE_DELAYS.badges)}
              className="cosmos-rise flex flex-wrap items-center gap-3 justify-center mb-3 sm:mb-6"
            >
              <a href={GITHUB_REPO_URL} target="_blank" rel="noopener noreferrer">
                <Badge
                  variant="outline"
                  className="gap-1.5 cursor-pointer hover:bg-muted/50 transition-colors"
                >
                  <GithubIcon className="w-3.5 h-3.5" />
                  {t('landing.hero.badge_opensource')}
                </Badge>
              </a>
              {/* LIA's own account, followed from the first screen (owner, 2026-12-13). */}
              <a href={LIA_INSTAGRAM_URL} target="_blank" rel="noopener noreferrer">
                <Badge
                  variant="outline"
                  className="gap-1.5 cursor-pointer hover:bg-muted/50 transition-colors"
                >
                  <InstagramIcon className="w-3.5 h-3.5" />
                  {t('landing.hero.badge_instagram')}
                </Badge>
              </a>
              <span className="hidden text-xs text-muted-foreground whitespace-nowrap sm:inline">
                v{APP_VERSION} · {t('landing.footer.last_updated', { date: formattedDate })}
              </span>
            </div>

            <h1
              {...rise(RISE_DELAYS.title)}
              className="cosmos-rise cosmos-hero-title text-3xl mobile:text-4xl sm:text-5xl xl:text-6xl font-extrabold tracking-tight leading-[1.08] mb-4 sm:mb-6"
            >
              <span className="block">{t('landing.hero.title_line1')}</span>
              <span className="block">
                {t('landing.hero.title_line2_before')}
                <span className="cosmos-grad-text">{t('landing.hero.title_line2_highlight')}</span>
                {t('landing.hero.title_line2_after')}
              </span>
              <span className="block">{t('landing.hero.title_line3')}</span>
            </h1>

            {/* The tagline alone under the title (owner, 2026-11-15): what LIA
                connects and what it costs are said by the sections below. Under it,
                where LIA runs (owner, 2026-12-19). */}
            <p
              {...rise(RISE_DELAYS.lede)}
              className="cosmos-rise text-base mobile:text-lg font-semibold text-foreground/90 leading-relaxed"
            >
              {t('landing.hero.subtitle_top')}
            </p>
            <p
              {...rise(RISE_DELAYS.lede)}
              className="cosmos-rise mt-1 text-sm mobile:text-base font-medium text-muted-foreground leading-relaxed"
            >
              {t('landing.hero.platforms')}
            </p>
          </div>

          <div className="w-full min-w-0 text-center">
            {/* The three proofs, then the calls to action under them (owner, 2026-12-05). */}
            <div
              {...rise(RISE_DELAYS.trust)}
              className="cosmos-rise flex flex-col items-center justify-center gap-3 text-sm text-muted-foreground sm:flex-row sm:flex-wrap sm:gap-x-4 sm:gap-y-2"
            >
              {trustItems.map(({ icon: Icon, label }) => (
                <span
                  key={label}
                  className="flex max-w-full items-center justify-center gap-1.5 text-center leading-relaxed"
                >
                  <Icon className="w-4 h-4 shrink-0 text-primary" aria-hidden="true" />
                  {label}
                </span>
              ))}
            </div>

            <div
              {...rise(RISE_DELAYS.cta)}
              className="cosmos-rise mt-6 flex flex-col sm:flex-row sm:flex-wrap gap-3 justify-center"
            >
              <PresentationButton label={t('landing.hero.home_cta_presentation')} />
              {showsGuidedDemo && (
                <Button asChild variant="outline" size="lg" className="text-base px-5 gap-2">
                  <Link href={demoHref} data-testid="hero-cta-demo">
                    <PlayCircle className="w-5 h-5" aria-hidden="true" />
                    {t('landing.hero.home_cta_demo')}
                  </Link>
                </Button>
              )}
            </div>
          </div>
        </div>
      </div>

      <a
        href="#positioning"
        className="absolute bottom-6 left-1/2 -translate-x-1/2 flex min-h-11 flex-col items-center gap-2 rounded-md px-3 text-muted-foreground hover:text-foreground transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        aria-label={t('landing.hero.scroll_hint')}
      >
        <span className="text-xs">{t('landing.hero.scroll_hint')}</span>
        <ChevronDown className="w-5 h-5 animate-bounce-scroll" />
      </a>
    </section>
  );
}
