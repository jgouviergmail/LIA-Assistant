/**
 * QuickAccessCompact — the compact Help + Relations + Settings bar above the
 * briefing (Relations added by N-09: the CRM has no nav slot).
 *
 * What must hold, in order of consequence:
 *  1. every destination is reachable, in a stable order, and lands on the right
 *     localized URL — this component's whole purpose is findability;
 *  2. they are LINKS, not buttons: middle-click, open-in-new-tab and the "link"
 *     role are what a navigation owes its user (the previous implementation
 *     used `<button onClick={router.push}>`);
 *  3. every label AND its subline survive the compaction — the bar was made
 *     denser, not more silent;
 *  4. an anchor contains phrasing content only. The former card nested `<div>`s
 *     inside a `<button>`, which is invalid HTML; the rewrite must not carry
 *     that over to `<a>`.
 */

import { describe, it, expect } from 'vitest';

import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { AppConfigSeedContext } from '@/hooks/useAppConfig';
import { DashboardNavigationProvider } from '../DashboardNavigation';
import { QuickAccessCompact } from '../QuickAccessCompact';

/** The global i18n stub echoes keys, so labels ARE their keys here. */
const HELP = 'dashboard.quick_access_compact.help';
const HELP_SUB = 'dashboard.quick_access_compact.help_sub';
const RELATIONS = 'dashboard.quick_access_compact.relations';
const SETTINGS = 'dashboard.quick_access_compact.settings';
const SETTINGS_SUB = 'dashboard.quick_access_compact.settings_sub';
const CAPABILITIES = 'dashboard.quick_access_compact.capabilities';
const ACTIONS = 'dashboard.quick_access_compact.actions';
const WORLD = 'navigation.world';
const WORLD_SUB = 'dashboard.quick_access_compact.world_sub';

/** The layout's read of the configuration, the world offered or not. */
function withWorld(offered: boolean) {
  return appConfigFixture({
    features: { world_enabled: offered },
    capabilities: { world: { enabled: offered, family: 'social' } },
  });
}

/** The bar as the dashboard draws it: under the layout, the world offered by default. */
function renderBar(lng = 'fr', worldOffered = true) {
  return renderWithProviders(
    <AppConfigSeedContext.Provider value={withWorld(worldOffered)}>
      <QuickAccessCompact lng={lng} />
    </AppConfigSeedContext.Provider>
  );
}

describe('QuickAccessCompact', () => {
  it('offers five destinations, in the order the questions come', () => {
    // The constellation earns a door here rather than a sixth nav slot: the
    // header row is already at its widest, and this is a place you visit
    // rather than a place you live. The action register (ADR-263) earns one
    // for the same reason — you come here to CHECK what was done. LIA's world
    // took the workboard's place between them (owner, 2026-11-20).
    renderBar();

    const links = screen.getAllByRole('link');
    expect(links).toHaveLength(5);
    expect(links[0]).toHaveAccessibleName(new RegExp(HELP));
    expect(links[1]).toHaveAccessibleName(new RegExp(CAPABILITIES));
    expect(links[2]).toHaveAccessibleName(new RegExp(WORLD));
    expect(links[3]).toHaveAccessibleName(new RegExp(ACTIONS));
    expect(links[4]).toHaveAccessibleName(new RegExp(SETTINGS));
  });

  it('sends the world entry to LIA’s world, with its subline, and no longer to the board', () => {
    renderBar();

    const world = screen.getByRole('link', { name: new RegExp(WORLD) });
    expect(world).toHaveAttribute('href', '/fr/dashboard/world');
    expect(within(world).getByText(WORLD_SUB)).toBeInTheDocument();
    expect(screen.queryAllByRole('link').map(link => link.getAttribute('href'))).not.toContain(
      '/fr/dashboard/workboard'
    );
  });

  it('draws no world tile where the instance does not offer the world', () => {
    renderBar('fr', false);

    expect(screen.queryByRole('link', { name: new RegExp(WORLD) })).not.toBeInTheDocument();
    expect(screen.getAllByRole('link')).toHaveLength(4);
  });

  it('draws no world tile before the configuration answers', () => {
    renderWithProviders(<QuickAccessCompact lng="fr" />);

    expect(screen.queryByRole('link', { name: new RegExp(WORLD) })).not.toBeInTheDocument();
  });

  it('draws no world tile in the world’s own dashboard, where the reader already stands', () => {
    renderWithProviders(
      <AppConfigSeedContext.Provider value={withWorld(true)}>
        <DashboardNavigationProvider onNavigate={() => true}>
          <QuickAccessCompact lng="fr" />
        </DashboardNavigationProvider>
      </AppConfigSeedContext.Provider>
    );

    expect(screen.queryByRole('link', { name: new RegExp(WORLD) })).not.toBeInTheDocument();
    expect(screen.getAllByRole('link')).toHaveLength(4);
  });

  it('does NOT duplicate a destination the header already carries', () => {
    // Relations has a nav slot (`lib/dashboard-nav.ts`), so a tile here would
    // be a second door to the same room. Asserted, not merely dropped:
    // otherwise nothing stops it coming back.
    renderWithProviders(<QuickAccessCompact lng="fr" />);

    expect(screen.queryByRole('link', { name: new RegExp(RELATIONS) })).not.toBeInTheDocument();
    expect(screen.queryAllByRole('link').map(link => link.getAttribute('href'))).not.toContain(
      '/fr/dashboard/relations'
    );
  });

  it('sends the action entry to the register', () => {
    renderWithProviders(<QuickAccessCompact lng="fr" />);

    expect(screen.getByRole('link', { name: new RegExp(ACTIONS) })).toHaveAttribute(
      'href',
      '/fr/dashboard/actions'
    );
  });

  it('sends the capabilities entry to the constellation', () => {
    renderWithProviders(<QuickAccessCompact lng="fr" />);

    expect(screen.getByRole('link', { name: new RegExp(CAPABILITIES) })).toHaveAttribute(
      'href',
      '/fr/dashboard/capabilities'
    );
  });

  it('links to the localized FAQ and settings pages', () => {
    renderWithProviders(<QuickAccessCompact lng="fr" />);

    expect(screen.getByRole('link', { name: new RegExp(HELP) })).toHaveAttribute(
      'href',
      '/fr/dashboard/faq'
    );
    expect(screen.getByRole('link', { name: new RegExp(SETTINGS) })).toHaveAttribute(
      'href',
      '/fr/dashboard/settings'
    );
  });

  it('honours the current locale in both links', () => {
    renderWithProviders(<QuickAccessCompact lng="de" />);

    expect(screen.getByRole('link', { name: new RegExp(HELP) })).toHaveAttribute(
      'href',
      '/de/dashboard/faq'
    );
    expect(screen.getByRole('link', { name: new RegExp(SETTINGS) })).toHaveAttribute(
      'href',
      '/de/dashboard/settings'
    );
  });

  it('keeps both sublines — density must not cost information', () => {
    renderWithProviders(<QuickAccessCompact lng="fr" />);

    const help = screen.getByRole('link', { name: new RegExp(HELP) });
    expect(within(help).getByText(HELP_SUB)).toBeInTheDocument();

    const settings = screen.getByRole('link', { name: new RegExp(SETTINGS) });
    expect(within(settings).getByText(SETTINGS_SUB)).toBeInTheDocument();
  });

  it('navigates with anchors, never with buttons', () => {
    renderWithProviders(<QuickAccessCompact lng="fr" />);

    expect(screen.queryAllByRole('button')).toHaveLength(0);
  });

  it('puts only phrasing content inside each anchor (valid HTML)', () => {
    const { container } = renderWithProviders(<QuickAccessCompact lng="fr" />);

    // `<a>` accepts phrasing content only: a div/p/heading inside it is invalid
    // markup, which is exactly what the previous card did inside its button.
    const flowInsideAnchor = container.querySelectorAll(
      'a div, a p, a h1, a h2, a h3, a h4, a h5, a h6, a section, a ul, a li'
    );
    expect(flowInsideAnchor).toHaveLength(0);
  });

  it('renders all actions inside ONE bar, not detached cards', () => {
    const { container } = renderBar();

    const links = Array.from(container.querySelectorAll('a'));
    expect(links).toHaveLength(5);
    // ONE parent for all of them: that is what makes it a bar rather than a
    // grid of cards, whatever the number of destinations.
    const parents = new Set(links.map(link => link.parentElement));
    expect(parents.size).toBe(1);
    // The shared bar belongs to a named navigation landmark, with its heading.
    expect(
      screen.getByRole('navigation', { name: 'dashboard.quick_access_compact.title' })
    ).toContainElement(links[0]);
  });
});
