/**
 * The destination table: order, the gated entries, the one filter both
 * renderers read (a gated destination whose flag is off does not exist), and
 * the row they draw from it — groups included (owner, 2026-11-20).
 */

import { describe, expect, it } from 'vitest';

import {
  DASHBOARD_DESTINATIONS,
  DASHBOARD_NAV_GROUPS,
  destinationPath,
  navEntries,
  visibleDestinations,
  type DashboardNavEntry,
} from '../dashboard-nav';
import { isSettingsSectionToken } from '../settings-sections';

/** An entry as one readable token: a segment, or `group:<id>[members]`. */
function describeEntry(entry: DashboardNavEntry): string {
  if (entry.kind === 'destination') return entry.destination.segment;
  const members = [...entry.destinations.map(d => d.segment), ...entry.settingsSections];
  return `group:${entry.group.id}[${members.join(',')}]`;
}

describe('DASHBOARD_DESTINATIONS', () => {
  it('follows the owner’s order, with Writing directly after Knowledge', () => {
    const segments = DASHBOARD_DESTINATIONS.map(d => d.segment);
    expect(segments).toEqual([
      '',
      'chat',
      'tools',
      'sms',
      'relations',
      'meetings',
      'workboard',
      'spaces',
      'writing',
      'weather',
      'world',
      'media',
      'focus',
      'theatre',
      'language',
      'health',
      'notifications',
      'settings',
      'faq',
    ]);
  });

  it('gates each optional destination on instance availability', () => {
    const gated = DASHBOARD_DESTINATIONS.filter(d => d.feature !== undefined);
    expect(gated.map(d => [d.segment, d.feature])).toEqual([
      ['tools', 'workbench_enabled'],
      ['sms', 'sms_enabled'],
      ['meetings', 'meetings_enabled'],
      ['workboard', 'workboard_enabled'],
      ['spaces', 'rag_spaces_enabled'],
      ['writing', 'writing_enabled'],
      ['world', 'world_enabled'],
      ['media', 'media_enabled'],
      ['theatre', 'theatre_enabled'],
      ['language', 'language_quarter_enabled'],
    ]);
  });

  it('reaches Focus, Theatre and the Language Quarter through the personal growth group', () => {
    const grouped = DASHBOARD_DESTINATIONS.filter(d => d.group !== undefined);
    expect(grouped.map(d => [d.segment, d.group])).toEqual([
      ['focus', 'personal_growth'],
      ['theatre', 'personal_growth'],
      ['language', 'personal_growth'],
      ['health', 'personal_growth'],
    ]);
  });
});

describe('DASHBOARD_NAV_GROUPS', () => {
  it('names each group with a navigation key and declares only real settings sections', () => {
    for (const group of Object.values(DASHBOARD_NAV_GROUPS)) {
      expect(group.labelKey).toMatch(/^navigation\./);
      for (const token of group.settingsSections) {
        expect(isSettingsSectionToken(token)).toBe(true);
      }
    }
  });

  it('offers health as a page and keeps settings out of the group', () => {
    expect(DASHBOARD_NAV_GROUPS.personal_growth.settingsSections).toEqual([]);
  });
});

describe('navEntries', () => {
  it('draws the group right before the alerts, its members in the owner’s order', () => {
    const entries = navEntries(DASHBOARD_DESTINATIONS, () => true).map(describeEntry);
    expect(entries).toEqual([
      '',
      'chat',
      'tools',
      'sms',
      'relations',
      'meetings',
      'workboard',
      'spaces',
      'writing',
      'weather',
      'world',
      'media',
      'group:personal_growth[focus,theatre,language,health]',
      'notifications',
      'settings',
      'faq',
    ]);
  });

  it('keeps in a group only the members offered', () => {
    const offered = visibleDestinations({});
    const entries = navEntries(offered, token => token === 'health-metrics').map(describeEntry);
    expect(entries).toContain('group:personal_growth[focus,health]');
  });

  it('keeps the group in place when only its health page is offered', () => {
    const withoutFocus = DASHBOARD_DESTINATIONS.filter(
      d => d.group === undefined || d.segment === 'health'
    );
    const entries = navEntries(withoutFocus, () => true).map(describeEntry);
    expect(entries.indexOf('group:personal_growth[health]')).toBe(
      entries.indexOf('notifications') - 1
    );
  });

  it('draws no group when none of its members is offered', () => {
    const withoutMembers = DASHBOARD_DESTINATIONS.filter(d => d.group === undefined);
    const entries = navEntries(withoutMembers, () => false);
    expect(entries.some(entry => entry.kind === 'group')).toBe(false);
    expect(entries).toHaveLength(withoutMembers.length);
  });

  it('never draws a destination the instance does not offer', () => {
    const entries = navEntries(visibleDestinations({}), () => false).map(describeEntry);
    for (const segment of ['world', 'tools', 'sms', 'meetings', 'workboard', 'spaces', 'writing']) {
      expect(entries).not.toContain(segment);
    }
  });
});

describe('visibleDestinations', () => {
  it('hides optional destinations while their flags are off or unknown', () => {
    for (const features of [
      undefined,
      null,
      {},
      { meetings_enabled: false, writing_enabled: false },
    ]) {
      const segments = visibleDestinations(features).map(d => d.segment);
      expect(segments).not.toContain('meetings');
      expect(segments).not.toContain('world');
      expect(segments).not.toContain('tools');
      expect(segments).not.toContain('sms');
      expect(segments).not.toContain('spaces');
      expect(segments).not.toContain('writing');
      expect(segments).not.toContain('workboard');
      expect(segments).not.toContain('theatre');
      expect(segments).not.toContain('language');
      expect(segments).toEqual([
        '',
        'chat',
        'relations',
        'weather',
        'focus',
        'health',
        'notifications',
        'settings',
        'faq',
      ]);
    }
  });

  it('offers it, in place, when the instance has the feature on', () => {
    const segments = visibleDestinations({
      theatre_enabled: true,
      language_quarter_enabled: true,
      meetings_enabled: true,
      world_enabled: true,
      media_enabled: true,
      workbench_enabled: true,
      sms_enabled: true,
      rag_spaces_enabled: true,
      writing_enabled: true,
      workboard_enabled: true,
    }).map(d => d.segment);
    expect(segments).toEqual(DASHBOARD_DESTINATIONS.map(d => d.segment));
    // The owner places Writing directly between Knowledge and Weather.
    expect(segments.indexOf('tools')).toBe(segments.indexOf('chat') + 1);
    expect(segments.indexOf('sms')).toBe(segments.indexOf('tools') + 1);
    expect(segments.indexOf('writing')).toBe(segments.indexOf('spaces') + 1);
    expect(segments.indexOf('weather')).toBe(segments.indexOf('writing') + 1);
    expect(segments.indexOf('world')).toBe(segments.indexOf('weather') + 1);
    // The owner (2026-11-26): the TV guides and the cinema right after the world.
    expect(segments.indexOf('media')).toBe(segments.indexOf('world') + 1);
    // The owner (2026-11-11): the workboard right after the meetings — it had
    // no door in the header since ADR-276 (D16), only a settings section.
    expect(segments.indexOf('workboard')).toBe(segments.indexOf('meetings') + 1);
    expect(segments.indexOf('spaces')).toBe(segments.indexOf('workboard') + 1);
  });

  it('offers the workboard only where the instance offers it', () => {
    const offered = visibleDestinations({ workboard_enabled: true }).map(d => d.segment);
    expect(offered).toContain('workboard');
    expect(visibleDestinations({ workboard_enabled: false }).map(d => d.segment)).not.toContain(
      'workboard'
    );
  });

  it('routes the new destination like every other one', () => {
    expect(destinationPath('meetings')).toBe('/dashboard/meetings');
    expect(destinationPath('sms')).toBe('/dashboard/sms');
    expect(destinationPath('workboard')).toBe('/dashboard/workboard');
    expect(destinationPath('writing')).toBe('/dashboard/writing');
  });
});
