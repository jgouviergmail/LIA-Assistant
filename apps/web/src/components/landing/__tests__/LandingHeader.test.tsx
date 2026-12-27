/**
 * The landing header's navigation — the row a visitor reads first.
 *
 * Two things about it were decided on measurements rather than taste, and
 * neither is visible in the JSX at a glance:
 *
 *  - the ORDER of the entries is an owner arbitration, and it changed: the
 *    release band used to close the row ("read the product first, its news
 *    last"); it now sits immediately after "Présentation", so the news is the
 *    second thing offered. Both are pages since the home became short
 *    (owner, 2026-12-19), no longer anchors of a long home document;
 *  - the release entry is EXCLUDED from the row below `xl`. The row starts at
 *    1024px; two extra entries previously collided with the logo there. The
 *    maps entry, which opens the page links right after the release entry,
 *    joins the row at `xl` for the
 *    same reason. The width itself is guarded in a real browser by
 *    `e2e/smoke/landing-nav-row.spec.ts`; what is guarded HERE is that the
 *    mechanism keeping it out — the responsive class — still exists, since
 *    dropping it is a one-word edit no other unit assertion would notice.
 *
 * The mobile menu carries every entry at every size: it is the row's escape
 * hatch, so the exclusion above must never reach it.
 */

import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/**
 * Callbacks handed to `IntersectionObserver`. The global stub records nothing,
 * and the scroll spy is only observable by driving them.
 */
const observedCallbacks: IntersectionObserverCallback[] = [];

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));
vi.mock('@/components/LanguageSelector', () => ({
  LanguageSelector: () => <div data-testid="language-selector" />,
}));
vi.mock('@/components/theme-toggle', () => ({
  ThemeToggle: () => <div data-testid="theme-toggle" />,
}));

import { LandingHeader } from '../LandingHeader';

beforeEach(() => {
  observedCallbacks.length = 0;
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: IntersectionObserverCallback) {
        observedCallbacks.push(callback);
      }
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
    }
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/**
 * Navigation labels in DOM order. Scoped to the `landing.nav.*` namespace and
 * stripped of the right-hand account actions (which share that namespace) so
 * the logo, the login link and the CTA never shift the assertions.
 */
const ACCOUNT_ACTIONS = ['landing.nav.login', 'landing.nav.get_started', 'landing.nav.install'];

function navLabels(): string[] {
  return screen
    .getAllByRole('link')
    .map(link => link.textContent ?? '')
    .filter(label => label.startsWith('landing.nav.') && !ACCOUNT_ACTIONS.includes(label));
}

const PAGE_LINKS_IN_ORDER = [
  'landing.nav.maps',
  'landing.nav.story',
  'landing.nav.philosophy',
  'landing.nav.technical',
  'landing.nav.blog',
  'landing.nav.faq',
  'landing.nav.more',
];

describe('LandingHeader navigation', () => {
  it('lists the release entry immediately after the presentation entry', () => {
    render(<LandingHeader lng="fr" />);

    const labels = navLabels();
    expect(labels[0]).toBe('landing.nav.features');
    expect(labels[1]).toBe('landing.nav.changelog');
  });

  it('keeps the page links in their arbitrated order, after the product entries', () => {
    render(<LandingHeader lng="fr" />);

    expect(navLabels().slice(2)).toEqual(PAGE_LINKS_IN_ORDER);
  });

  it('keeps the release entry out of the row below xl', () => {
    render(<LandingHeader lng="fr" />);

    const entry = screen.getByRole('link', { name: 'landing.nav.changelog' });
    expect(entry.className).toContain('hidden');
    expect(entry.className).toContain('xl:block');
  });

  it('keeps the maps entry out of the row below xl, right after the release entry', () => {
    render(<LandingHeader lng="fr" />);

    const labels = navLabels();
    expect(labels.indexOf('landing.nav.maps')).toBe(labels.indexOf('landing.nav.changelog') + 1);
    const entry = screen.getByRole('link', { name: 'landing.nav.maps' });
    expect(entry).toHaveAttribute('href', '/maps');
    expect(entry.className).toContain('hidden');
    expect(entry.className).toContain('xl:block');
    // A page without the flag stays in the row at every width.
    expect(screen.getByRole('link', { name: 'landing.nav.story' }).className).not.toContain(
      'xl:block'
    );
  });

  it('returns keyboard focus to the menu control when Escape closes the menu', () => {
    render(<LandingHeader lng="fr" />);
    const trigger = screen.getByRole('button', { name: 'common.menu' });
    fireEvent.click(trigger);
    const link = document.getElementById('landing-mobile-menu')?.querySelector('a');
    expect(link).toBeTruthy();
    link?.focus();
    expect(link).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(document.getElementById('landing-mobile-menu')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
  });

  it('opens the presentation and the news as pages of their own', () => {
    // The home page became short (owner, 2026-12-19): what it carried lives on
    // /presentation, the news on /changelog. fr is the default locale, unprefixed.
    render(<LandingHeader lng="fr" />);

    expect(screen.getByRole('link', { name: 'landing.nav.features' })).toHaveAttribute(
      'href',
      '/presentation'
    );
    expect(screen.getByRole('link', { name: 'landing.nav.changelog' })).toHaveAttribute(
      'href',
      '/changelog'
    );
  });

  it('prefixes those pages for a non-default locale', () => {
    render(<LandingHeader lng="en" />);

    expect(screen.getByRole('link', { name: 'landing.nav.features' })).toHaveAttribute(
      'href',
      '/en/presentation'
    );
    expect(screen.getByRole('link', { name: 'landing.nav.changelog' })).toHaveAttribute(
      'href',
      '/en/changelog'
    );
  });

  it('marks the page the visitor is on', () => {
    render(<LandingHeader lng="fr" current="presentation" />);

    const entry = screen.getByRole('link', { name: 'landing.nav.features' });
    expect(entry).toHaveAttribute('aria-current', 'page');
    expect(entry.className).toContain('text-primary');
    expect(screen.getByRole('link', { name: 'landing.nav.story' })).not.toHaveAttribute(
      'aria-current'
    );
  });

  it('offers one solid call to action, the installation, beside a discreet sign-in', () => {
    // Accounts on this instance are reserved to a few people (owner, 2026-12-20):
    // signing in stays reachable, creating an account is never promoted here.
    render(<LandingHeader lng="fr" />);

    const install = screen.getByRole('link', { name: 'landing.nav.install' });
    expect(install).toHaveAttribute(
      'href',
      'https://github.com/jgouviergmail/LIA-Assistant#quick-start'
    );
    expect(install).toHaveAttribute('target', '_blank');
    expect(install).toHaveAttribute('rel', expect.stringContaining('noopener'));
    expect(screen.getByRole('link', { name: 'landing.nav.login' })).toHaveAttribute(
      'href',
      '/login'
    );
    expect(screen.queryByRole('link', { name: 'landing.nav.get_started' })).toBeNull();
    expect(screen.queryByRole('link', { name: 'landing.hero.home_cta_primary' })).toBeNull();
  });

  it('keeps account creation out of the mobile menu as well', () => {
    render(<LandingHeader lng="fr" />);
    fireEvent.click(screen.getByRole('button', { name: 'common.menu' }));

    const menu = document.getElementById('landing-mobile-menu');
    expect(menu).toBeTruthy();
    const names = Array.from(menu?.querySelectorAll('a') ?? []).map(link => link.textContent);
    expect(names).toContain('landing.nav.install');
    expect(names).not.toContain('landing.nav.get_started');
    expect(names).not.toContain('landing.hero.home_cta_primary');
  });

  it('turns opaque once the page has scrolled past the transparent band', () => {
    render(<LandingHeader lng="fr" />);
    const banner = screen.getByRole('banner');
    expect(banner.className).toContain('bg-transparent');

    act(() => {
      Object.defineProperty(window, 'scrollY', { value: 200, configurable: true });
      window.dispatchEvent(new Event('scroll'));
    });

    // Transparent over the hero, solid over content — otherwise the links sit
    // on whatever the page happens to be showing behind them.
    expect(banner.className).not.toContain('bg-transparent');
    expect(banner.className).toContain('backdrop-blur-xl');
    Object.defineProperty(window, 'scrollY', { value: 0, configurable: true });
  });

  it('closes the mobile menu on Escape', () => {
    // A menu that only closes by pointer traps a keyboard user behind it.
    render(<LandingHeader lng="fr" />);
    const toggle = screen.getByRole('button', { name: 'common.menu' });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');

    fireEvent.keyDown(document, { key: 'Escape' });

    expect(screen.getByRole('button', { name: 'common.menu' })).toHaveAttribute(
      'aria-expanded',
      'false'
    );
  });

  it('offers every entry in the mobile menu, in the same order', () => {
    render(<LandingHeader lng="fr" />);
    fireEvent.click(screen.getByRole('button', { name: 'common.menu' }));

    const labels = navLabels();
    // Both blocks are in the DOM at once (the row is hidden by CSS, not by
    // React), so each entry appears twice — and both must read the same way.
    const anchors = labels.reduce<number[]>(
      (found, label, index) => (label === 'landing.nav.features' ? [...found, index] : found),
      []
    );
    expect(anchors).toHaveLength(2);
    anchors.forEach(index => expect(labels[index + 1]).toBe('landing.nav.changelog'));
    expect(labels.slice(anchors[1] + 2)).toEqual(PAGE_LINKS_IN_ORDER);
  });
});
