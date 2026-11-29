/**
 * Content contract of the two gallery tabs.
 *
 * The carousel's behaviour is covered by LandingCarousel.test.tsx; what is at
 * stake here is what each tab FEEDS it: the full capture inventory, the full
 * deck, distinct names, and the deliberate asymmetry on the full-screen view
 * (captures are dense and light, a deck slide is already served at its
 * readable width and weighs 2 MB).
 *
 * The global i18n stub echoes keys and drops interpolation, which would give
 * the 15 slides one identical name — so this file installs a stub that keeps
 * the variables.
 */

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key: string, vars?: Record<string, string | number>) =>
      vars ? `${key}(${Object.values(vars).join(',')})` : key,
    i18n: { language: 'fr', changeLanguage: vi.fn() },
  }),
}));

import { PresentationSection } from '../PresentationSection';
import { ScreenshotsSection } from '../ScreenshotsSection';
import { GallerySection } from '../editorial/GallerySection';
import homeProof from '../../../../public/screenshots/manifest.json';
import applicationProof from '../../../../public/screenshots/proof/manifest.json';
import extendedProof from '../../../../public/screenshots/proof/extended-manifest.json';
import monitoringProof from '../../../../public/screenshots/proof/grafana-manifest.json';
import worldProof from '../../../../public/screenshots/proof/world-manifest.json';

/** Thumbnails are the only per-slide named controls: one per view. */
function thumbnailNames(): string[] {
  return screen
    .getAllByRole('button')
    .map(b => b.getAttribute('aria-label') ?? '')
    .filter(name => !name.startsWith('common.'));
}

/** Public path of a capture's static variant, with its campaign revision. */
function variant(file: string, width: number, revision: string): string {
  return `/screenshots/variants/${file}-${width}.webp?v=${revision}`;
}

/** The stage draws a variant and offers the larger ones; the original waits for full screen. */
function expectStageVariants(image: HTMLElement, file: string, revision: string): void {
  expect(image).toHaveAttribute('src', variant(file, 1024, revision));
  expect(image.getAttribute('srcset')).toContain(`${variant(file, 640, revision)} 640w`);
  expect(image.getAttribute('srcset')).toContain(variant(file, 1600, revision));
}

describe('ScreenshotsSection', () => {
  it('shows a static variant on the stage and the revisioned original in full screen', async () => {
    const user = userEvent.setup();
    render(<ScreenshotsSection view="dossier" />);
    const src = `/screenshots/proof/dossier.png?v=${applicationProof.revision}`;
    const image = screen.getByRole('img', { name: 'landing.screenshots.proof.dossier' });
    expectStageVariants(image, 'dossier', applicationProof.revision);
    await user.click(screen.getByRole('button', { name: 'common.expand_image' }));
    expect(within(screen.getByRole('dialog')).getByRole('img')).toHaveAttribute('src', src);
  });

  it('uses the monitoring revision for the Grafana images', () => {
    render(<ScreenshotsSection monitoring />);
    const image = screen.getByRole('img', { name: 'landing.screenshots.proof.grafana_overview' });
    expectStageVariants(image, 'grafana-overview', monitoringProof.revision);
  });

  it('loads no original until the visitor asks for the full-screen view', () => {
    // The regression this pins: every thumbnail, the ambient band and the stage
    // drew the 0.35-0.8 MB originals — 9.2 MB before the reader scrolled.
    const { container } = render(<ScreenshotsSection />);
    const sources = [...container.querySelectorAll('img')].map(img => img.getAttribute('src'));
    expect(sources.length).toBeGreaterThan(32);
    expect(sources.filter(src => !src?.startsWith('/screenshots/variants/'))).toEqual([]);
    const thumbnail = within(
      screen.getByRole('button', { name: 'landing.screenshots.proof.radio' })
    ).getByRole('presentation', { hidden: true });
    expect(thumbnail).toHaveAttribute('src', variant('radio', 256, applicationProof.revision));
    expect(thumbnail).not.toHaveAttribute('srcset');
  });

  it('starts with daily workflows and offers all 58 distinct application views', async () => {
    const user = userEvent.setup();
    render(<ScreenshotsSection />);

    const names = thumbnailNames();
    expect(names).toHaveLength(58);
    expect(new Set(names).size).toBe(58);
    expect(applicationProof.images).toHaveLength(12);
    const extendedImages: { file: string }[] = extendedProof.images;
    expect(extendedImages).toHaveLength(44);
    // The v6.0.0 spaces follow the meetings, in the README's own group order.
    const spaces = ['writing', 'media', 'media_cinema', 'theatre', 'language_quarter', 'focus'].map(
      key => `landing.screenshots.proof.${key}`
    );
    const writingAt = names.indexOf(spaces[0]);
    expect(names.indexOf('landing.screenshots.proof.meeting_templates')).toBe(writingAt - 1);
    expect(names.slice(writingAt, writingAt + spaces.length)).toEqual(spaces);
    // The day opens on the dashboard and what reached the person, then the inbox LIA sorted.
    expect(names.slice(0, 11)).toEqual(
      [
        'dashboard',
        'dashboard_actions',
        'notifications',
        'chat_selection',
        'tools',
        'tools_mail_analysis',
        'tools_mail_analysis_classify',
        'tools_mail_analysis_phone',
        'tools_mail_ask',
        'tools_mail_assist',
        'tools_search',
      ].map(key => `landing.screenshots.proof.${key}`)
    );
    // The World capture belongs to its chapter (7) and is not repeated here.
    expect(names).not.toContain('landing.screenshots.proof.world');
    expect(names).toContain('landing.screenshots.proof.radio');
    expect(names).toContain('landing.screenshots.proof.relations');
    expect(names).toContain('landing.screenshots.proof.meetings');
    expect(names).toEqual(
      expect.arrayContaining(
        applicationProof.images.map(
          image => `landing.screenshots.proof.${image.file.replace('.png', '')}`
        )
      )
    );
    expect(names).toEqual(
      expect.arrayContaining(
        extendedImages.map(
          image =>
            `landing.screenshots.proof.${image.file.replace('.png', '').replaceAll('-', '_')}`
        )
      )
    );
    expect(names).not.toContain('landing.screenshots.proof.grafana_overview');
    const src = `/screenshots/dashboard-wide.png?v=${homeProof.revision}`;
    const image = screen.getByRole('img', { name: names[0] });
    expectStageVariants(image, 'dashboard-wide', homeProof.revision);
    // The gallery uses the readable viewport capture and preserves its source in full screen.
    await user.click(screen.getByRole('button', { name: 'common.expand_image' }));
    expect(within(screen.getByRole('dialog')).getByRole('img')).toHaveAttribute('src', src);
  });

  it('shows the same current Tools capture in its chapter and workflow gallery', () => {
    const chapter = render(<ScreenshotsSection view="tools" />);

    expectStageVariants(
      screen.getByRole('img', { name: 'landing.screenshots.proof.tools' }),
      'tools',
      extendedProof.revision
    );
    expect(extendedProof.images.find(image => image.file === 'tools.png')).toMatchObject({
      width: 1440,
      height: 1100,
    });
    chapter.unmount();

    render(<ScreenshotsSection />);
    expect(thumbnailNames()).toContain('landing.screenshots.proof.tools');
  });

  it('opens the fictional World session capture at its original revision in full screen', async () => {
    const user = userEvent.setup();
    render(<ScreenshotsSection view="world" />);
    const src = `/screenshots/proof/lia-world.jpg?v=${worldProof.revision}`;
    expectStageVariants(
      screen.getByRole('img', { name: 'landing.screenshots.proof.world' }),
      'lia-world',
      worldProof.revision
    );
    expect(worldProof.images[0]).toMatchObject({ width: 1600, height: 1050 });
    await user.click(screen.getByRole('button', { name: 'common.expand_image' }));
    expect(within(screen.getByRole('dialog')).getByRole('img')).toHaveAttribute('src', src);
    await user.keyboard('{Escape}');
    expect(screen.getByRole('button', { name: 'common.expand_image' })).toHaveFocus();
  });

  it('reaches the last application view by keyboard and keeps its campaign revision in full screen', async () => {
    const user = userEvent.setup();
    render(<ScreenshotsSection />);

    const carousel = screen.getByRole('group', { name: 'landing.gallery.tab_screens' });
    carousel.focus();
    await user.keyboard('{End}');

    const src = `/screenshots/proof/administration.png?v=${applicationProof.revision}`;
    expectStageVariants(
      screen.getByRole('img', { name: 'landing.screenshots.proof.administration' }),
      'administration',
      applicationProof.revision
    );
    expect(
      screen.getByRole('button', { name: 'landing.screenshots.proof.administration' })
    ).toHaveAttribute('aria-current', 'true');
    await user.click(screen.getByRole('button', { name: 'common.expand_image' }));
    expect(within(screen.getByRole('dialog')).getByRole('img')).toHaveAttribute('src', src);
  });

  it('offers full-screen inspection of application and monitoring captures', () => {
    render(<ScreenshotsSection />);
    expect(screen.getByRole('button', { name: 'common.expand_image' })).toBeInTheDocument();
  });

  it('lets an operator inspect the three dedicated monitoring views', async () => {
    const user = userEvent.setup();
    render(<ScreenshotsSection monitoring />);

    expect(thumbnailNames()).toEqual([
      'landing.screenshots.proof.grafana_overview',
      'landing.screenshots.proof.grafana_costs',
      'landing.screenshots.proof.grafana_activity',
    ]);
    expect(
      screen.getByRole('group', { name: 'landing.platform.dashboard_title' })
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: 'landing.screenshots.proof.grafana_overview' })
    ).toBeVisible();
    const costs = screen.getByRole('button', { name: 'landing.screenshots.proof.grafana_costs' });
    await user.click(costs);
    expect(costs).toHaveFocus();
    expect(costs).toHaveAttribute('aria-current', 'true');
    expect(
      screen.getByRole('img', { name: 'landing.screenshots.proof.grafana_costs' })
    ).toBeVisible();
    expect(screen.getByRole('button', { name: 'common.expand_image' })).toBeVisible();
    const activity = screen.getByRole('button', {
      name: 'landing.screenshots.proof.grafana_activity',
    });
    activity.focus();
    await user.keyboard('{Enter}');
    expect(activity).toHaveFocus();
    expect(activity).toHaveAttribute('aria-current', 'true');
    const src = `/screenshots/proof/grafana-activity.png?v=${monitoringProof.revision}`;
    expectStageVariants(
      screen.getByRole('img', { name: 'landing.screenshots.proof.grafana_activity' }),
      'grafana-activity',
      monitoringProof.revision
    );
    await user.click(screen.getByRole('button', { name: 'common.expand_image' }));
    expect(within(screen.getByRole('dialog')).getByRole('img')).toHaveAttribute('src', src);
  });
});

describe('GallerySection', () => {
  it('starts with application screenshots and lets the keyboard switch to the presentation', async () => {
    const user = userEvent.setup();
    render(<GallerySection />);

    const screens = screen.getByRole('tab', { name: 'landing.gallery.tab_screens' });
    const slides = screen.getByRole('tab', { name: 'landing.gallery.tab_slides' });
    expect(screens).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel', { name: 'landing.gallery.tab_screens' })).toBeVisible();
    expect(screen.getByRole('img', { name: 'landing.screenshots.proof.dashboard' })).toBeVisible();
    expect(screen.getByText('landing.gallery.provenance')).toBeVisible();
    expect(screen.getByRole('button', { name: 'common.expand_image' })).toBeVisible();

    screens.focus();
    await user.keyboard('{ArrowRight}');
    expect(slides).toHaveFocus();
    expect(slides).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel', { name: 'landing.gallery.tab_slides' })).toBeVisible();
    expect(screen.getByRole('img', { name: 'landing.presentation.slide_alt(1)' })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'common.expand_image' })).not.toBeInTheDocument();
  });
});

describe('PresentationSection', () => {
  it('feeds the carousel the 15 slides in order', () => {
    render(<PresentationSection />);

    const names = thumbnailNames();
    expect(names).toHaveLength(15);
    expect(names[0]).toBe('landing.presentation.slide_alt(1)');
    expect(names[14]).toBe('landing.presentation.slide_alt(15)');
  });

  it('captions each slide with its position — the deck has no other title', () => {
    const { container } = render(<PresentationSection />);
    expect(container.querySelector('[aria-live="polite"]')).toHaveTextContent(
      'landing.presentation.slide_counter(1,15)'
    );
  });

  it('does not offer the full-screen view (a slide is a 2 MB asset)', () => {
    render(<PresentationSection />);
    expect(screen.queryByRole('button', { name: 'common.expand_image' })).toBeNull();
  });
});
