/**
 * The destination table: order, the gated entries, the one filter both
 * renderers read (a gated destination whose flag is off does not exist), and
 * the row they draw from it — its three rubrics included (owner, 2026-12-01).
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

const EVERY_FLAG = {
  feed_enabled: true,
  theatre_enabled: true,
  language_quarter_enabled: true,
  meetings_enabled: true,
  world_enabled: true,
  media_enabled: true,
  news_enabled: true,
  workbench_enabled: true,
  sms_enabled: true,
  rag_spaces_enabled: true,
  writing_enabled: true,
  workboard_enabled: true,
} as const;

describe('DASHBOARD_DESTINATIONS', () => {
  it('follows the owner’s order: the three rubrics after Relations, the world after them', () => {
    const segments = DASHBOARD_DESTINATIONS.map(d => d.segment);
    expect(segments).toEqual([
      '',
      'feed',
      'chat',
      'tools',
      'sms',
      'relations',
      'weather',
      'media',
      'news',
      'meetings',
      'workboard',
      'spaces',
      'writing',
      'focus',
      'theatre',
      'language',
      'health',
      'world',
      'notifications',
      'settings',
      'faq',
    ]);
  });

  it('gates each optional destination on instance availability', () => {
    const gated = DASHBOARD_DESTINATIONS.filter(d => d.feature !== undefined);
    expect(gated.map(d => [d.segment, d.feature])).toEqual([
      ['feed', 'feed_enabled'],
      ['tools', 'workbench_enabled'],
      ['sms', 'sms_enabled'],
      ['media', 'media_enabled'],
      ['news', 'news_enabled'],
      ['meetings', 'meetings_enabled'],
      ['workboard', 'workboard_enabled'],
      ['spaces', 'rag_spaces_enabled'],
      ['writing', 'writing_enabled'],
      ['theatre', 'theatre_enabled'],
      ['language', 'language_quarter_enabled'],
      ['world', 'world_enabled'],
    ]);
  });

  it('reaches eleven pages through the three rubrics', () => {
    const grouped = DASHBOARD_DESTINATIONS.filter(d => d.group !== undefined);
    expect(grouped.map(d => [d.segment, d.group])).toEqual([
      ['weather', 'inform'],
      ['media', 'inform'],
      ['news', 'inform'],
      ['meetings', 'document'],
      ['workboard', 'document'],
      ['spaces', 'document'],
      ['writing', 'document'],
      ['focus', 'training'],
      ['theatre', 'training'],
      ['language', 'training'],
      ['health', 'training'],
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

  it('offers health as a page and keeps settings out of the practice group', () => {
    expect(DASHBOARD_NAV_GROUPS.training.settingsSections).toEqual([]);
  });
});

describe('navEntries', () => {
  it('draws the row the owner asked for, each rubric with its members in order', () => {
    const entries = navEntries(DASHBOARD_DESTINATIONS, () => true).map(describeEntry);
    expect(entries).toEqual([
      '',
      'feed',
      'chat',
      'tools',
      'sms',
      'relations',
      'group:inform[weather,media,news]',
      'group:document[meetings,workboard,spaces,writing]',
      'group:training[focus,theatre,language,health]',
      'world',
      'notifications',
      'settings',
      'faq',
    ]);
  });

  it('keeps in a group only the members offered', () => {
    const offered = visibleDestinations({ media_enabled: true });
    const entries = navEntries(offered, token => token === 'health-metrics').map(describeEntry);
    expect(entries).toContain('group:inform[weather,media]');
    expect(entries).toContain('group:training[focus,health]');
  });

  it('draws a rubric this instance offers one door of as that door, in the rubric’s place', () => {
    // No Media, no News: the weather stands alone, and a menu of one choice is no menu.
    const entries = navEntries(visibleDestinations({}), () => true).map(describeEntry);
    expect(entries).toEqual([
      '',
      'chat',
      'relations',
      'weather',
      'group:training[focus,health]',
      'notifications',
      'settings',
      'faq',
    ]);
  });

  it('keeps the practice rubric in place when only its health page is offered', () => {
    const withoutFocus = DASHBOARD_DESTINATIONS.filter(
      d => d.group !== 'training' || d.segment === 'health'
    );
    const entries = navEntries(withoutFocus, () => true).map(describeEntry);
    expect(entries.indexOf('health')).toBe(entries.indexOf('world') - 1);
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
    expect(entries.join(' ')).not.toMatch(/group:document/);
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
    const segments = visibleDestinations(EVERY_FLAG).map(d => d.segment);
    expect(segments).toEqual(DASHBOARD_DESTINATIONS.map(d => d.segment));
    expect(segments.indexOf('tools')).toBe(segments.indexOf('chat') + 1);
    // The owner (2026-12-14, ADR-422): the feed right after Home, before the chat.
    expect(segments.indexOf('feed')).toBe(segments.indexOf('') + 1);
    // The owner (2026-12-01): Relations, then what informs, what documents, what trains.
    expect(segments.indexOf('weather')).toBe(segments.indexOf('relations') + 1);
    expect(segments.indexOf('meetings')).toBe(segments.indexOf('news') + 1);
    expect(segments.indexOf('focus')).toBe(segments.indexOf('writing') + 1);
    expect(segments.indexOf('world')).toBe(segments.indexOf('health') + 1);
    expect(segments.indexOf('notifications')).toBe(segments.indexOf('world') + 1);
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
