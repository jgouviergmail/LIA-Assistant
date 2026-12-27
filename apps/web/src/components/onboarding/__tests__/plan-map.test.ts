/**
 * The map of the application, as the plan of the tour draws it: the header's
 * own row, read in sections.
 */
import { describe, expect, it } from 'vitest';

import { offeredNavEntries } from '@/components/dashboard/offered-destinations';
import {
  DASHBOARD_DESTINATIONS,
  DASHBOARD_NAV_GROUPS,
  type DashboardDestination,
  type DashboardNavEntry,
} from '@/lib/dashboard-nav';

import { firstPages, planSections } from '../steps/plan-map';
import { configWith } from './tour-test-kit';

const destination = (segment: DashboardDestination['segment']): DashboardDestination => {
  const found = DASHBOARD_DESTINATIONS.find(entry => entry.segment === segment);
  if (!found) throw new Error(`no destination ${segment}`);
  return found;
};
const door = (segment: DashboardDestination['segment']): DashboardNavEntry => ({
  kind: 'destination',
  destination: destination(segment),
});
const group = (
  id: keyof typeof DASHBOARD_NAV_GROUPS,
  segments: readonly DashboardDestination['segment'][]
): DashboardNavEntry => ({
  kind: 'group',
  group: DASHBOARD_NAV_GROUPS[id],
  destinations: segments.map(destination),
  settingsSections: [],
});
const shape = (entries: readonly DashboardNavEntry[]) =>
  planSections(entries).map(section => [section.id, section.pages.map(page => page.segment)]);

describe('the sections of the map', () => {
  it('are the essentials, each group of the header under its name, then the rest', () => {
    const entries = [
      door(''),
      door('chat'),
      group('inform', ['weather', 'news']),
      group('training', ['focus', 'health']),
      door('settings'),
      door('faq'),
    ];

    expect(shape(entries)).toEqual([
      ['essentials', ['', 'chat']],
      ['inform', ['weather', 'news']],
      ['training', ['focus', 'health']],
      ['more', ['settings', 'faq']],
    ]);
    expect(planSections(entries).map(section => section.labelKey)).toEqual([
      'onboarding.plan.essentials',
      'navigation.inform',
      'navigation.training',
      'onboarding.plan.more',
    ]);
  });

  it('put with the rest the one door a group is reduced to: it is no essential', () => {
    // A group this instance offers one door of is that door, in the group's place.
    const entries = [door(''), door('weather'), group('training', ['focus']), door('settings')];

    expect(shape(entries)).toEqual([
      ['essentials', ['']],
      ['training', ['focus']],
      ['more', ['weather', 'settings']],
    ]);
  });

  it('draw no empty section', () => {
    expect(shape([door(''), door('chat')])).toEqual([['essentials', ['', 'chat']]]);
    expect(shape([])).toEqual([]);
  });

  it('hold every page the header offers, each once', () => {
    const entries = offeredNavEntries(configWith(), false);
    const offered = entries.flatMap(entry =>
      entry.kind === 'group' ? entry.destinations : [entry.destination]
    );

    const drawn = planSections(entries).flatMap(section => section.pages);

    expect(drawn.map(page => page.segment).sort()).toEqual(
      offered.map(page => page.segment).sort()
    );
  });
});

describe('the first pages', () => {
  it('are the home page, the chat and the tools, where the map holds them', () => {
    const sections = planSections(offeredNavEntries(configWith(), false));

    expect(firstPages(sections).map(page => page.segment)).toEqual(['', 'chat', 'tools']);
  });

  it('leave out what the instance does not offer', () => {
    const sections = planSections(offeredNavEntries(configWith({ workbench: false }), false));

    expect(firstPages(sections).map(page => page.segment)).toEqual(['', 'chat']);
  });
});
