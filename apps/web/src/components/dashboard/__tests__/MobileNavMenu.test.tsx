import { act } from '@testing-library/react';
/**
 * Mobile navigation through the logo (A2).
 *
 * Below `md` the header's `<nav>` is hidden and nothing replaced it: from the
 * chat, a phone user could reach the dashboard and NOTHING else. What must hold
 * now:
 *
 *  - every destination the desktop nav offers is reachable — a menu missing one
 *    would strand that page on phones, silently;
 *  - the current page is announced, not merely tinted (`aria-current`);
 *  - the trigger is a NAMED native button: it is the only interactive landmark
 *    in that corner, and an unnamed one is a dead end for a screen reader.
 */

import { describe, it, expect, vi } from 'vitest';
import { Disc } from '@/lib/icons';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import {
  DASHBOARD_DESTINATIONS,
  DASHBOARD_NAV_GROUPS,
  destinationPath,
  navEntries,
  visibleDestinations,
} from '@/lib/dashboard-nav';

import { MobileNavMenu } from '../MobileNavMenu';

const GROUP = 'navigation.training';
const GROUPS = Object.values(DASHBOARD_NAV_GROUPS);

/** The menu as it opens: the destinations of the row, and ONE entry per group. */
const FOLDED_ITEMS =
  DASHBOARD_DESTINATIONS.filter(destination => destination.group === undefined).length +
  GROUPS.length;

/** Every group unfolded: each entry stays, its members come under it. */
const EVERY_ITEM =
  DASHBOARD_DESTINATIONS.length +
  GROUPS.reduce((sum, group) => sum + group.settingsSections.length, 0) +
  GROUPS.length;

/** Mirrors the layout's own localized path builder. */
const buildHref = (route: string) => `/fr${route}`;
const translate = (key: string) => key;

function render(activeSegment = '') {
  return renderWithProviders(
    <MobileNavMenu
      buildHref={buildHref}
      translate={translate}
      isActiveRoute={segment => segment === activeSegment}
      triggerLabel="Menu"
    />
  );
}

/** Unfolds every rubric of the open menu. */
async function unfoldAll(user: ReturnType<typeof render>['user']) {
  for (const group of GROUPS) {
    const entry = await screen.findByRole('menuitem', { name: group.labelKey });
    if (entry.getAttribute('aria-expanded') !== 'true') await user.click(entry);
  }
}

/** Opens the menu, then every rubric's sub-menu. */
async function openUnfolded(user: ReturnType<typeof render>['user']) {
  await user.click(screen.getByRole('button', { name: 'Menu' }));
  await unfoldAll(user);
}

describe('MobileNavMenu — the trigger', () => {
  it('is a named native button', () => {
    render();
    const trigger = screen.getByRole('button', { name: 'Menu' });
    expect(trigger).toBeInTheDocument();
    expect(trigger).toHaveAttribute('type', 'button');
  });

  it('shows nothing until it is opened', () => {
    render();
    expect(screen.queryByRole('menuitem')).not.toBeInTheDocument();
  });
});

describe('MobileNavMenu — the destinations', () => {
  it('offers every destination the desktop nav has', async () => {
    // A missing entry would strand that page on phones, and only there.
    const { user } = render();
    await openUnfolded(user);

    for (const { labelKey } of DASHBOARD_DESTINATIONS) {
      expect(await screen.findByRole('menuitem', { name: labelKey })).toBeInTheDocument();
    }
  });

  it('links each one to its localized route', async () => {
    const { user } = render();
    await openUnfolded(user);

    for (const { segment, labelKey } of DASHBOARD_DESTINATIONS) {
      const item = await screen.findByRole('menuitem', { name: labelKey });
      expect(item).toHaveAttribute('href', `/fr${destinationPath(segment)}`);
    }
  });

  it('keeps "go home" reachable, which the logo alone used to provide', async () => {
    // Turning the logo into a menu must not cost the gesture it replaced.
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'Menu' }));

    const home = await screen.findByRole('menuitem', { name: 'navigation.dashboard' });
    expect(home).toHaveAttribute('href', '/fr/dashboard');
  });

  it('announces the current page rather than only tinting it', async () => {
    const { user } = render('chat');
    await user.click(screen.getByRole('button', { name: 'Menu' }));

    expect(await screen.findByRole('menuitem', { name: 'navigation.chat' })).toHaveAttribute(
      'aria-current',
      'page'
    );
    expect(
      await screen.findByRole('menuitem', { name: 'navigation.settings' })
    ).not.toHaveAttribute('aria-current');
  });

  it('marks the root as current at the dashboard root', async () => {
    const { user } = render('');
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    expect(await screen.findByRole('menuitem', { name: 'navigation.dashboard' })).toHaveAttribute(
      'aria-current',
      'page'
    );
  });

  it('opens from the keyboard', async () => {
    // The trigger replaces a link: it must stay reachable without a pointer.
    const { user } = render();
    const trigger = screen.getByRole('button', { name: 'Menu' });
    act(() => trigger.focus());
    expect(trigger).toHaveFocus();

    await user.keyboard('{Enter}');

    expect(await screen.findByRole('menuitem', { name: 'navigation.chat' })).toBeInTheDocument();
  });

  it('renders one entry per destination of the row and per group, each member once unfolded', async () => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    expect(await screen.findAllByRole('menuitem')).toHaveLength(FOLDED_ITEMS);

    await unfoldAll(user);
    expect(await screen.findAllByRole('menuitem')).toHaveLength(EVERY_ITEM);
  });
});

describe('MobileNavMenu — the sub-menu of a rubric (owner, 2026-11-21 and 2026-12-01)', () => {
  it('is ONE folded entry: the group keeps the menu short', async () => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'Menu' }));

    const entry = await screen.findByRole('menuitem', { name: GROUP });
    expect(entry).toHaveAttribute('aria-expanded', 'false');
    expect(entry).not.toHaveAttribute('href');
    expect(screen.queryByRole('menuitem', { name: 'navigation.focus' })).not.toBeInTheDocument();
    expect(screen.queryByRole('group', { name: GROUP })).not.toBeInTheDocument();
  });

  it('unfolds its pages under its entry, the menu staying open', async () => {
    const { user } = render();
    await openUnfolded(user);

    const entry = screen.getByRole('menuitem', { name: GROUP });
    expect(entry).toHaveAttribute('aria-expanded', 'true');
    const group = screen.getByRole('group', { name: GROUP });
    expect(entry).toHaveAttribute('aria-controls', group.id);
    const items = within(group).getAllByRole('menuitem');
    expect(items.map(item => item.textContent)).toEqual([
      'navigation.focus',
      'navigation.theatre',
      'navigation.language',
      'navigation.health',
    ]);
    for (const item of items) {
      expect(item.querySelector('svg[aria-hidden="true"]')).not.toBeNull();
    }
    // Unfolding is not choosing: the rest of the menu is still there.
    expect(screen.getByRole('menuitem', { name: 'navigation.chat' })).toBeInTheDocument();

    await user.click(entry);
    expect(entry).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('menuitem', { name: 'navigation.focus' })).not.toBeInTheDocument();
  });

  it('unfolds from the keyboard', async () => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    const entry = await screen.findByRole('menuitem', { name: GROUP });
    act(() => entry.focus());

    await user.keyboard('{Enter}');

    expect(entry).toHaveAttribute('aria-expanded', 'true');
    expect(await screen.findByRole('menuitem', { name: 'navigation.focus' })).toBeInTheDocument();
    expect(entry).toHaveFocus();
  });

  it('opens health as a localized page and omits habits', async () => {
    const { user } = render();
    await openUnfolded(user);

    expect(await screen.findByRole('menuitem', { name: 'navigation.health' })).toHaveAttribute(
      'href',
      '/fr/dashboard/health'
    );
    expect(
      screen.queryByRole('menuitem', { name: 'settings.habits.title' })
    ).not.toBeInTheDocument();
  });

  it('lists the row in the owner’s order, each rubric folded', async () => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'Menu' }));

    const items = (await screen.findAllByRole('menuitem')).map(item => item.textContent);
    expect(items.slice(items.indexOf('navigation.relations'))).toEqual([
      'navigation.relations',
      'navigation.inform',
      'navigation.document',
      GROUP,
      'navigation.world',
      'navigation.notifications',
      'navigation.settings',
      'navigation.faq',
    ]);
  });

  it('unfolds what informs and what documents, each with its own pages', async () => {
    const { user } = render();
    await openUnfolded(user);

    const pagesOf = (name: string) =>
      within(screen.getByRole('group', { name }))
        .getAllByRole('menuitem')
        .map(item => item.textContent);
    expect(pagesOf('navigation.inform')).toEqual([
      'navigation.weather',
      'navigation.media',
      'navigation.news',
    ]);
    expect(pagesOf('navigation.document')).toEqual([
      'navigation.meetings',
      'navigation.workboard',
      'navigation.spaces',
      'navigation.writing',
    ]);
  });

  it('opens by itself while one of its pages is on screen, and announces it', async () => {
    const { user } = render('theatre');
    await user.click(screen.getByRole('button', { name: 'Menu' }));

    expect(await screen.findByRole('menuitem', { name: GROUP })).toHaveAttribute(
      'aria-expanded',
      'true'
    );
    expect(screen.getByRole('menuitem', { name: 'navigation.theatre' })).toHaveAttribute(
      'aria-current',
      'page'
    );
  });

  it('draws no group entry when the instance offers none of its members', async () => {
    const { user } = renderWithProviders(
      <MobileNavMenu
        buildHref={buildHref}
        translate={translate}
        isActiveRoute={() => false}
        triggerLabel="Menu"
        entries={navEntries(
          DASHBOARD_DESTINATIONS.filter(destination => destination.group === undefined),
          () => false
        )}
      />
    );
    await user.click(screen.getByRole('button', { name: 'Menu' }));

    await screen.findAllByRole('menuitem');
    expect(screen.queryByRole('menuitem', { name: GROUP })).not.toBeInTheDocument();
    expect(screen.queryByText(GROUP)).not.toBeInTheDocument();
  });
});

describe('DASHBOARD_DESTINATIONS — the contract', () => {
  it('has no duplicate segment', () => {
    const segments = DASHBOARD_DESTINATIONS.map(d => d.segment);
    expect(new Set(segments).size).toBe(segments.length);
  });

  it('builds the root without a trailing segment', () => {
    expect(destinationPath('')).toBe('/dashboard');
    expect(destinationPath('chat')).toBe('/dashboard/chat');
  });

  it('names every destination with a navigation key', () => {
    // A wrong namespace would render the raw key in the menu.
    for (const { labelKey } of DASHBOARD_DESTINATIONS) {
      expect(labelKey).toMatch(/^navigation\./);
    }
  });
});

describe('MobileNavMenu — instance-gated destinations (ADR-258)', () => {
  it('renders exactly the destinations the layout hands it', async () => {
    const { user } = renderWithProviders(
      <MobileNavMenu
        buildHref={buildHref}
        translate={translate}
        isActiveRoute={() => false}
        triggerLabel="Menu"
        entries={navEntries(
          visibleDestinations({
            feed_enabled: true,
            meetings_enabled: false,
            world_enabled: true,
            media_enabled: true,
            news_enabled: true,
            workbench_enabled: true,
            sms_enabled: true,
            rag_spaces_enabled: true,
            workboard_enabled: true,
            theatre_enabled: true,
            language_quarter_enabled: true,
            writing_enabled: true,
          }),
          () => true
        )}
      />
    );
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    expect(screen.getByRole('menuitem', { name: 'navigation.sms' })).toBeInTheDocument();
    // The meetings are not offered: the rubric unfolds without them, and stays short.
    expect(await screen.findAllByRole('menuitem')).toHaveLength(FOLDED_ITEMS);
    await user.click(screen.getByRole('menuitem', { name: 'navigation.document' }));
    expect(screen.queryByRole('menuitem', { name: 'navigation.meetings' })).not.toBeInTheDocument();
    // The workboard's door on a phone (owner, 2026-11-11).
    expect(screen.getByRole('menuitem', { name: 'navigation.workboard' })).toHaveAttribute(
      'href',
      '/fr/dashboard/workboard'
    );
    expect(screen.getByRole('menuitem', { name: 'navigation.spaces' })).toHaveAttribute(
      'href',
      '/fr/dashboard/spaces'
    );
    const knowledge = screen.getByRole('menuitem', { name: 'navigation.spaces' });
    const writing = screen.getByRole('menuitem', { name: 'navigation.writing' });
    const entries = await screen.findAllByRole('menuitem');
    expect(entries[entries.indexOf(knowledge) + 1]).toBe(writing);
    expect(writing).toHaveAttribute('href', '/fr/dashboard/writing');
    await unfoldAll(user);
    expect(screen.getByRole('menuitem', { name: 'navigation.language' })).toHaveAttribute(
      'href',
      '/fr/dashboard/language'
    );
    expect(await screen.findAllByRole('menuitem')).toHaveLength(EVERY_ITEM - 1);
  });

  it('offers the meetings page where the instance has the feature on', async () => {
    const { user } = renderWithProviders(
      <MobileNavMenu
        buildHref={buildHref}
        translate={translate}
        isActiveRoute={() => false}
        triggerLabel="Menu"
        entries={navEntries(
          visibleDestinations({
            meetings_enabled: true,
            world_enabled: true,
            workbench_enabled: true,
          }),
          () => true
        )}
      />
    );
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    expect(await screen.findByRole('menuitem', { name: 'navigation.meetings' })).toHaveAttribute(
      'href',
      '/fr/dashboard/meetings'
    );
  });
});

describe('MobileNavMenu — the recorder entry (ADR-259)', () => {
  it('renders the action as a menu item after the destinations and runs it', async () => {
    const onSelect = vi.fn();
    const { user } = renderWithProviders(
      <MobileNavMenu
        buildHref={buildHref}
        translate={translate}
        isActiveRoute={() => false}
        triggerLabel="Menu"
        actions={[{ label: 'meetings.header.record', icon: Disc, onSelect }]}
      />
    );
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    const items = await screen.findAllByRole('menuitem');
    expect(items.at(-1)).toHaveAccessibleName('meetings.header.record');
    await user.click(items.at(-1)!);
    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it('turns the trigger red, pulsing, and names the live state', () => {
    renderWithProviders(
      <MobileNavMenu
        buildHref={buildHref}
        translate={translate}
        isActiveRoute={() => false}
        triggerLabel="Menu"
        actions={[
          {
            label: 'meetings.header.stop',
            icon: Disc,
            tone: 'destructive',
            onSelect: vi.fn(),
          },
        ]}
        live={{ label: 'meetings.header.live_label' }}
      />
    );
    const trigger = screen.getByRole('button', { name: 'meetings.header.live_label' });
    expect(trigger).toHaveClass('animate-pulse');
    expect(screen.queryByRole('button', { name: 'Menu' })).not.toBeInTheDocument();
  });

  it('lists every action in the order given, each running its own command', async () => {
    const record = vi.fn();
    const radio = vi.fn();
    const { user } = renderWithProviders(
      <MobileNavMenu
        buildHref={buildHref}
        translate={translate}
        isActiveRoute={() => false}
        triggerLabel="Menu"
        actions={[
          { label: 'meetings.header.record', icon: Disc, onSelect: record },
          { label: 'radio.header.start', icon: Disc, onSelect: radio },
        ]}
      />
    );
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    const items = await screen.findAllByRole('menuitem');
    expect(items).toHaveLength(FOLDED_ITEMS + 2);
    expect(items.slice(-2).map(item => item.textContent)).toEqual([
      'meetings.header.record',
      'radio.header.start',
    ]);
    await user.click(items.at(-1)!);
    expect(radio).toHaveBeenCalledTimes(1);
    expect(record).not.toHaveBeenCalled();
  });

  it('keeps the plain trigger and no extra item without an action', async () => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    expect(await screen.findAllByRole('menuitem')).toHaveLength(FOLDED_ITEMS);
  });
});
