/**
 * The header row from `lg`: one icon per destination, and a group as ONE icon
 * opening its members (owner, 2026-11-20: « Dévelop. personnel »).
 *
 * What must hold:
 *  - the group's trigger is a NAMED native button, like every icon of the row,
 *    and it opens from the keyboard;
 *  - its menu lists the pages, then the settings sections, each linked to its
 *    localized route;
 *  - a page of the group on screen is SAID — on the trigger and in the menu —
 *    not only tinted.
 */

import { describe, expect, it } from 'vitest';

import { renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { DASHBOARD_DESTINATIONS, navEntries } from '@/lib/dashboard-nav';

import { DashboardHeaderNav } from '../DashboardHeaderNav';

const GROUP = 'navigation.personal_growth';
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
  it('draws the row: the destinations as named links, the group as one named button', () => {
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

    const trigger = within(nav).getByRole('button', { name: GROUP });
    expect(trigger).toHaveAttribute('type', 'button');
    expect(trigger).not.toHaveAttribute('title');
    expect(trigger).toHaveAttribute('aria-haspopup', 'menu');
  });

  it('stands right before the alerts', () => {
    render();
    const nav = screen.getByRole('navigation');
    const icons = Array.from(nav.children);
    const trigger = screen.getByRole('button', { name: GROUP });
    const alerts = screen.getByRole('link', { name: 'navigation.notifications' });

    expect(icons.indexOf(alerts)).toBe(icons.indexOf(trigger) + 1);
  });

  it('lists the pages, then the settings sections, each on its localized route', async () => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name: GROUP }));

    const group = await screen.findByRole('group', { name: GROUP });
    const items = within(group).getAllByRole('menuitem');
    expect(items.map(item => [item.textContent, item.getAttribute('href')])).toEqual([
      ['navigation.focus', '/fr/dashboard/focus'],
      ['navigation.theatre', '/fr/dashboard/theatre'],
      ['navigation.language', '/fr/dashboard/language'],
      ['navigation.health', '/fr/dashboard/health'],
    ]);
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
