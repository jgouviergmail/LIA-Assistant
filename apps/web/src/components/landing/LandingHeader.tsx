'use client';

import { useState, useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import Link from 'next/link';
import Image from 'next/image';
import { Menu, X } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import { ThemeToggle } from '@/components/theme-toggle';
import { MotionToggle } from '@/components/landing/cosmic/MotionToggle';
import { LanguageSelector } from '@/components/LanguageSelector';
import { LIA_MARK_SRC } from '@/lib/brand';
import { INSTALL_GUIDE_URL } from '@/components/landing/constants';
import { cn } from '@/lib/utils';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import type { Language } from '@/i18n/settings';

/** One separate page of the public site, as the nav links it. */
interface NavPage {
  readonly id: NavPageId;
  /** i18n key of its label. */
  readonly key: string;
  /** Unlocalized path. */
  readonly href: string;
  /** Keep a destination's dedicated assets for an actual visit. */
  readonly prefetch?: false;
  /**
   * Hide it in the desktop row below `xl`.
   *
   * The row starts at 1024px; its extra entries join at 1280px so the logo,
   * links and account actions keep their own space. The menu below 1024px
   * carries every entry; both footers also keep these links available.
   */
  readonly xlOnly?: boolean;
}

/** The pages the header links, by the id a page names itself with. */
export type NavPageId =
  'presentation' | 'changelog' | 'maps' | 'story' | 'why' | 'how' | 'blog' | 'faq' | 'more';

interface LandingHeaderProps {
  lng: string;
  /** The page the visitor is on, marked `aria-current` in the row and the menu. */
  current?: NavPageId;
}

/**
 * The product's own pages, first: the full presentation, then what just
 * shipped. Both were anchors of a long home page; since the home became a
 * short answer (owner, 2026-12-19) they are pages of their own. The release
 * entry keeps its place right after the presentation (owner arbitration
 * 2026-08-19) and joins the row at `xl`.
 */
const PRODUCT_LINKS: readonly NavPage[] = [
  { id: 'presentation', key: 'landing.nav.features', href: '/presentation' },
  { id: 'changelog', key: 'landing.nav.changelog', href: '/changelog', xlOnly: true },
];

/**
 * Links to the other pages — order: Maps, Story, Philosophy, Technical, Blog,
 * FAQ, More.
 *
 * "Maps" opens them, right after the release entry (owner arbitration
 * 2026-09-24: « entre Nouveautés et Story »). The 880px row has no room left
 * for it (`smoke/landing-nav-row.spec.ts`), so it joins the row at `xl`,
 * exactly like the release entry beside it.
 */
const PAGE_LINKS: readonly NavPage[] = [
  { id: 'maps', key: 'landing.nav.maps', href: '/maps', xlOnly: true, prefetch: false },
  { id: 'story', key: 'landing.nav.story', href: '/story' },
  { id: 'why', key: 'landing.nav.philosophy', href: '/why' },
  { id: 'how', key: 'landing.nav.technical', href: '/how' },
  { id: 'blog', key: 'landing.nav.blog', href: '/blog' },
  { id: 'faq', key: 'landing.nav.faq', href: '/faq' },
  { id: 'more', key: 'landing.nav.more', href: '/more' },
];

export function LandingHeader({ lng, current }: LandingHeaderProps) {
  const { t } = useTranslation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  // Accounts on this instance are reserved to a few people (owner, 2026-12-20):
  // signing in stays reachable, creating an account is offered from the login
  // page only, never promoted here.
  const loginHref = buildLocalizedPath('/login', lng as Language);

  useEffect(() => {
    const handleScroll = () => {
      setScrolled(window.scrollY > 20);
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    handleScroll();
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  // Close mobile menu on navigation or Escape key
  const handleNavClick = () => setMobileOpen(false);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && mobileOpen) {
        setMobileOpen(false);
        menuButtonRef.current?.focus();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [mobileOpen]);

  return (
    <header
      className={cn(
        'fixed top-0 left-0 right-0 z-50 transition-all duration-300',
        scrolled || mobileOpen
          ? 'bg-background/95 backdrop-blur-xl shadow-sm border-b border-border/40'
          : 'bg-transparent'
      )}
    >
      <nav className="max-w-7xl mx-auto gutter-page">
        <div className="flex h-16 items-center justify-between gap-3">
          {/* Logo */}
          {/* The mark alone: « LIA » is written on it, so a word beside it would say it twice
              (owner, 2026-12-20); its `alt` names the link. */}
          <Link href={`/${lng}`} className="flex shrink-0 items-center">
            {/* `landing-logo`: the beat's heartbeat hook (ADR-330, amended). */}
            <Image src={LIA_MARK_SRC} alt="LIA" width={36} height={36} className="landing-logo" />
          </Link>

          {/* Desktop nav — compact: the product's pages, then the others. px-1.5 (not 2, not
              2.5): each added link costs the widest locale row (fr) more than
              it costs the others, because French labels are the longest —
              measured 2026-08-23 at the 880px breakpoint where the login and
              sign-up buttons first appear, the fr row ran 4px past the viewport
              while es, the next widest, still had 24px to spare. Each step down
              buys ~4px per link across the row. */}
          <div className="hidden lg:flex items-center gap-0.5">
            {PRODUCT_LINKS.map(page => (
              <NavRowLink
                key={page.id}
                page={page}
                lng={lng}
                current={current}
                label={t(page.key)}
              />
            ))}
            <span className="w-px h-4 bg-border mx-0.5" aria-hidden="true" />
            {PAGE_LINKS.map(page => (
              <NavRowLink
                key={page.id}
                page={page}
                lng={lng}
                current={current}
                label={t(page.key)}
              />
            ))}
          </div>

          {/* Right actions */}
          <div className="flex shrink-0 items-center gap-1.5">
            <div className="hidden sm:block">
              <LanguageSelector currentLocale={lng as Language} />
            </div>
            {/* From `xl` only: below it the link row is saturated (measured,
                see MotionToggle) — the mobile menu and the footer carry it. */}
            <MotionToggle className="hidden xl:inline-flex" />
            <ThemeToggle />
            <Link
              href={loginHref}
              className="hidden lg:inline-flex shrink-0 whitespace-nowrap rounded-lg px-2 py-2 text-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {t('landing.nav.login')}
            </Link>
            <Button asChild size="sm" className="hidden lg:inline-flex">
              <a href={INSTALL_GUIDE_URL} target="_blank" rel="noopener noreferrer">
                {t('landing.nav.install')}
              </a>
            </Button>

            {/* Mobile hamburger */}
            <Button
              variant="ghost"
              size="sm"
              ref={menuButtonRef}
              className="lg:hidden w-11 h-11 p-0"
              onClick={() => setMobileOpen(!mobileOpen)}
              aria-label={mobileOpen ? t('common.close') : t('common.menu')}
              aria-expanded={mobileOpen}
              aria-controls={mobileOpen ? 'landing-mobile-menu' : undefined}
            >
              {mobileOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </Button>
          </div>
        </div>

        {/* Mobile menu — solid background */}
        {mobileOpen && (
          <div
            id="landing-mobile-menu"
            className="lg:hidden max-h-[calc(100dvh-4rem)] overflow-y-auto border-t border-border/50 py-4 space-y-1 bg-background"
          >
            {PRODUCT_LINKS.map(page => (
              <NavMenuLink
                key={page.id}
                page={page}
                lng={lng}
                current={current}
                label={t(page.key)}
                onNavigate={handleNavClick}
              />
            ))}
            <div className="border-t border-border/30 my-2" />
            {PAGE_LINKS.map(page => (
              <NavMenuLink
                key={page.id}
                page={page}
                lng={lng}
                current={current}
                label={t(page.key)}
                onNavigate={handleNavClick}
              />
            ))}
            <div className="border-t border-border/50 mt-3 pt-3 flex items-center gap-2 px-4">
              <LanguageSelector currentLocale={lng as Language} />
              <MotionToggle />
              <Link
                href={loginHref}
                onClick={handleNavClick}
                className="text-sm font-medium text-muted-foreground hover:text-foreground"
              >
                {t('landing.nav.login')}
              </Link>
            </div>
            <div className="px-4 pt-2">
              <Button asChild size="sm" className="w-full">
                <a
                  href={INSTALL_GUIDE_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={handleNavClick}
                >
                  {t('landing.nav.install')}
                </a>
              </Button>
            </div>
          </div>
        )}
      </nav>
    </header>
  );
}

interface NavLinkProps {
  page: NavPage;
  lng: string;
  current: NavPageId | undefined;
  label: string;
}

/** One entry of the desktop row; the page the visitor is on wears the accent. */
function NavRowLink({ page, lng, current, label }: NavLinkProps) {
  const active = current === page.id;
  return (
    <Link
      href={buildLocalizedPath(page.href, lng as Language)}
      prefetch={page.prefetch}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'shrink-0 whitespace-nowrap px-1.5 py-2 text-sm font-medium rounded-md transition-colors',
        page.xlOnly && 'hidden xl:block',
        active
          ? 'text-primary bg-primary/10'
          : 'text-muted-foreground hover:text-foreground hover:bg-muted/50'
      )}
    >
      {label}
    </Link>
  );
}

/** One entry of the mobile menu, which carries every page at every size. */
function NavMenuLink({
  page,
  lng,
  current,
  label,
  onNavigate,
}: NavLinkProps & { onNavigate: () => void }) {
  const active = current === page.id;
  return (
    <Link
      href={buildLocalizedPath(page.href, lng as Language)}
      prefetch={page.prefetch}
      onClick={onNavigate}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'block px-4 py-2.5 text-sm font-medium rounded-md transition-colors',
        active
          ? 'text-primary bg-primary/10'
          : 'text-muted-foreground hover:text-foreground hover:bg-muted/50'
      )}
    >
      {label}
    </Link>
  );
}
