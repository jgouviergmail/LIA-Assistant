import Link from 'next/link';
import { initI18next } from '@/i18n';
import Image from 'next/image';
import { GithubIcon } from '@/components/icons/GithubIcon';
import { MotionToggle } from '@/components/landing/cosmic/MotionToggle';
import { LIA_MARK_SRC } from '@/lib/brand';
import { APP_VERSION } from '@/lib/version';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import type { Language } from '@/i18n/settings';

const GITHUB_REPO_URL = 'https://github.com/jgouviergmail/LIA-Assistant';

interface LandingFooterProps {
  lng: string;
}

export async function LandingFooter({ lng }: LandingFooterProps) {
  const { t } = await initI18next(lng);
  const lang = lng as Language;
  const year = new Date().getFullYear();

  const columns = [
    {
      title: t('landing.footer.product'),
      links: [
        // The long home page's anchors became a page of their own (owner, 2026-12-19).
        { label: t('landing.footer.features'), href: buildLocalizedPath('/presentation', lang) },
        {
          label: t('landing.footer.how_it_works'),
          href: `${buildLocalizedPath('/presentation', lang)}#features`,
        },
      ],
    },
    {
      title: t('landing.footer.resources'),
      links: [
        { label: t('landing.nav.maps'), href: buildLocalizedPath('/maps', lang), prefetch: false },
        { label: t('landing.footer.story'), href: buildLocalizedPath('/story', lang) },
        { label: t('landing.footer.philosophy'), href: buildLocalizedPath('/why', lang) },
        { label: t('landing.footer.technical'), href: buildLocalizedPath('/how', lang) },
        { label: t('landing.footer.blog'), href: buildLocalizedPath('/blog', lang) },
        { label: t('landing.footer.faq'), href: buildLocalizedPath('/faq', lang) },
        { label: t('landing.footer.more'), href: buildLocalizedPath('/more', lang) },
        { label: t('landing.nav.changelog'), href: buildLocalizedPath('/changelog', lang) },
      ],
    },
    {
      title: t('landing.footer.legal'),
      links: [
        { label: t('landing.footer.privacy'), href: buildLocalizedPath('/privacy', lang) },
        { label: t('landing.footer.terms'), href: buildLocalizedPath('/terms', lang) },
      ],
    },
    {
      title: t('landing.footer.community'),
      links: [{ label: 'GitHub', href: GITHUB_REPO_URL, external: true }],
    },
  ];

  return (
    <footer className="landing-footer border-t border-border pb-12">
      {/* Columns, on a full-width band; the bottom bar stays below it. */}
      <div className="landing-footer-band pt-12 pb-10">
        {/* Columns as wide as their links and the block centred: four equal
            columns left the short last one empty and shifted the menu ~95px left
            of the planet's crest (owner, 2026-10-30). */}
        <div className="max-w-7xl mx-auto gutter-page grid grid-cols-2 gap-8 mobile:grid-cols-[repeat(4,auto)] mobile:justify-center mobile:gap-x-16 lg:gap-x-24">
          {columns.map(({ title, links }) => (
            <div key={title}>
              <h3 className="text-sm font-semibold text-foreground mb-3">{title}</h3>
              <ul className="space-y-2">
                {links.map(({ label, href, ...rest }) => {
                  const isExternal = 'external' in rest;
                  const isAnchor = href.startsWith('#');

                  if (isExternal) {
                    return (
                      <li key={label}>
                        <a
                          href={href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors"
                        >
                          <GithubIcon className="w-3.5 h-3.5" />
                          {label}
                        </a>
                      </li>
                    );
                  }

                  if (isAnchor) {
                    return (
                      <li key={label}>
                        <a
                          href={href}
                          className="text-sm text-muted-foreground hover:text-foreground transition-colors"
                        >
                          {label}
                        </a>
                      </li>
                    );
                  }

                  return (
                    <li key={label}>
                      <Link
                        href={href}
                        prefetch={'prefetch' in rest ? rest.prefetch : undefined}
                        className="text-sm text-muted-foreground hover:text-foreground transition-colors"
                      >
                        {label}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
      </div>

      <div className="max-w-7xl mx-auto gutter-page">
        {/* Bottom bar */}
        <div className="border-t border-border pt-6 flex flex-col mobile:flex-row items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Image src={LIA_MARK_SRC} alt="LIA" width={28} height={28} />
            <span className="text-sm text-muted-foreground">
              {t('landing.footer.copyright', { year })} · v{APP_VERSION}
            </span>
          </div>
          {/* The page's pause control (WCAG 2.2.2), at every width: the header
              only has room for it from `xl`. */}
          <MotionToggle withLabel />
        </div>
      </div>
    </footer>
  );
}
