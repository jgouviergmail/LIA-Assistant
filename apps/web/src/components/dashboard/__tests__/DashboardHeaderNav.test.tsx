/**
 * The header row from `lg`: one icon per destination, and a group as ONE icon
 * opening its members (owner, 2026-11-20). Since 2026-12-01 the row holds three
 * rubrics: « S'informer », « Documenter » and « S'entraîner ».
 *
 * What must hold:
 *  - a group's trigger is a NAMED native button, like every icon of the row,
 *    and it opens from the keyboard;
 *  - its menu lists the pages, then the settings sections, each linked to its
 *    localized route;
 *  - a page of the group on screen is SAID — on the trigger and in the menu —
 *    not only tinted.
 */

import { describe, expect, it } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { DASHBOARD_DESTINATIONS, DASHBOARD_NAV_GROUPS, navEntries } from '@/lib/dashboard-nav';

import { DashboardHeaderNav } from '../DashboardHeaderNav';

const GROUP = 'navigation.training';
const ENTRIES = navEntries(DASHBOARD_DESTINATIONS, () => true);

function render(activeSegment = 'chat') {
  return renderWithProviders(
    <DashboardHeaderNav
      entries={ENTRIES}
      buildHref={route => `/fr${route}`}
      translate={key => key}
      isActiveRoute={segment => segment === activeSegment}
    />
  );
}

describe('DashboardHeaderNav', () => {
  it('draws the row: the destinations as named links, each group as one named button', () => {
    render();
    const nav = screen.getByRole('navigation');

    const links = within(nav).getAllByRole('link');
    expect(links.map(link => link.getAttribute('aria-label'))).toEqual(
      DASHBOARD_DESTINATIONS.filter(d => d.group === undefined).map(d => d.labelKey)
    );
    // Named for assistive technology; the sighted name is the row's own title
    // under the pointed icon (owner, 2026-11-26), which a browser tooltip would
    // double a second later.
    for (const link of links) expect(link).not.toHaveAttribute('title');

    const triggers = within(nav).getAllByRole('button');
    expect(triggers.map(trigger => trigger.getAttribute('aria-label'))).toEqual(
      Object.values(DASHBOARD_NAV_GROUPS).map(group => group.labelKey)
    );
    for (const trigger of triggers) {
      expect(trigger).toHaveAttribute('type', 'button');
      expect(trigger).not.toHaveAttribute('title');
      expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
    }
  });

  it('stands in the owner’s order: Relations, the three rubrics, the world, the alerts', () => {
    render();
    const nav = screen.getByRole('navigation');
    // The row's icons; its last child is the title drawn under the pointed one.
    const names = Array.from(nav.querySelectorAll('[data-dock-item]')).map(icon =>
      icon.getAttribute('aria-label')
    );

    expect(names.slice(names.indexOf('navigation.relations'))).toEqual([
      'navigation.relations',
      'navigation.inform',
      'navigation.document',
      'navigation.training',
      'navigation.world',
      'navigation.notifications',
      'navigation.settings',
      'navigation.faq',
    ]);
  });

  it.each([
    [
      'navigation.inform',
      [
        ['navigation.weather', '/fr/dashboard/weather'],
        ['navigation.media', '/fr/dashboard/media'],
        ['navigation.news', '/fr/dashboard/news'],
      ],
    ],
    [
      'navigation.document',
      [
        ['navigation.meetings', '/fr/dashboard/meetings'],
        ['navigation.workboard', '/fr/dashboard/workboard'],
        ['navigation.spaces', '/fr/dashboard/spaces'],
        ['navigation.writing', '/fr/dashboard/writing'],
      ],
    ],
    [
      'navigation.training',
      [
        ['navigation.focus', '/fr/dashboard/focus'],
        ['navigation.theatre', '/fr/dashboard/theatre'],
        ['navigation.language', '/fr/dashboard/language'],
        ['navigation.health', '/fr/dashboard/health'],
      ],
    ],
  ])('lists the pages of %s, each on its localized route', async (name, pages) => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name }));

    const group = await screen.findByRole('group', { name });
    const items = within(group).getAllByRole('menuitem');
    expect(items.map(item => [item.textContent, item.getAttribute('href')])).toEqual(pages);
  });

  it('opens from the keyboard and gives the focus back on Escape', async () => {
    const { user } = render();
    const trigger = screen.getByRole('button', { name: GROUP });
    trigger.focus();

    await user.keyboard('{Enter}');
    expect(await screen.findByRole('menuitem', { name: 'navigation.focus' })).toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menuitem', { name: 'navigation.focus' })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('says that the page on screen belongs to the group, on the trigger and in the menu', async () => {
    const { user } = render('language');
    const trigger = screen.getByRole('button', { name: GROUP });
    expect(trigger).toHaveAttribute('aria-current', 'true');
    // Only the rubric that holds the page says so.
    expect(screen.getByRole('button', { name: 'navigation.inform' })).not.toHaveAttribute(
      'aria-current'
    );

    await user.click(trigger);
    expect(await screen.findByRole('menuitem', { name: 'navigation.language' })).toHaveAttribute(
      'aria-current',
      'page'
    );
    expect(screen.getByRole('menuitem', { name: 'navigation.focus' })).not.toHaveAttribute(
      'aria-current'
    );
  });

  it('leaves the trigger plain while no page of the group is on screen', () => {
    render('settings');

    expect(screen.getByRole('button', { name: GROUP })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('link', { name: 'navigation.settings' })).toHaveAttribute(
      'aria-current',
      'page'
    );
  });
});
