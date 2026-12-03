/**
 * The destinations this instance offers NOW — the one list behind the header,
 * the menu the logo opens on a phone and the world's « Application » links.
 *
 * The deployment ceiling mounts a section's routes; the operator's switch can
 * still close them (ADR-280). A destination read from the ceiling alone stays
 * offered after the switch and leads to a refusal: the world's list did, and
 * the header's did for the meetings and the knowledge spaces.
 */
import { describe, expect, it } from 'vitest';

import { appConfigFixture } from '@/__tests__/fixtures/app-config';
import {
  offeredDestinations,
  offeredNavEntries,
  type OfferConfig,
} from '@/components/dashboard/offered-destinations';
import type { AppConfig } from '@/hooks/useAppConfig';
import {
  DASHBOARD_DESTINATIONS,
  type DashboardNavEntry,
  type DestinationFeatures,
} from '@/lib/dashboard-nav';

/** Every flag a destination names, on — derived, so a new gated destination is covered. */
const CEILINGS: DestinationFeatures = Object.fromEntries(
  DASHBOARD_DESTINATIONS.flatMap(d => (d.feature ? [[d.feature, true]] : []))
);

function config(
  features: DestinationFeatures,
  capabilities?: AppConfig['capabilities']
): OfferConfig {
  return { features, ...(capabilities ? { capabilities } : {}) };
}

const segments = (value: Parameters<typeof offeredDestinations>[0]) =>
  offeredDestinations(value).map(destination => destination.segment);

/** The table where the instance offers everything: the SMS then live in « Tools ». */
const EVERYTHING = DASHBOARD_DESTINATIONS.map(d => d.segment).filter(segment => segment !== 'sms');

describe('offeredDestinations', () => {
  it('is the whole table, in order, where the instance offers everything', () => {
    expect(segments(config(CEILINGS))).toEqual(EVERYTHING);
  });

  it('draws the SMS their own door only where the instance offers them and no tools', () => {
    // Owner, 2026-12-01: the SMS are a section of « Tools », right after the mailbox.
    expect(segments(config(CEILINGS))).not.toContain('sms');
    const withoutTools = config({ ...CEILINGS, workbench_enabled: false });
    expect(segments(withoutTools)).toContain('sms');
    expect(segments(withoutTools)).not.toContain('tools');
    const switchedOff = config(CEILINGS, { workbench: { enabled: false, family: 'work' } });
    expect(segments(switchedOff)).toContain('sms');
    // Neither door where the SMS themselves are closed.
    const noSms = config({ ...CEILINGS, workbench_enabled: false, sms_enabled: false });
    expect(segments(noSms)).not.toContain('sms');
  });

  it.each([
    ['theatre', 'theatre'],
    ['world', 'world'],
    ['workbench', 'tools'],
    ['meetings', 'meetings'],
    ['workboard', 'workboard'],
    ['rag_spaces', 'spaces'],
  ] as const)(
    'withdraws a destination whose capability the operator switched off: %s',
    (capability, segment) => {
      const off = config(CEILINGS, { [capability]: { enabled: false, family: 'work' } });
      const on = config(CEILINGS, { [capability]: { enabled: true, family: 'work' } });

      expect(segments(off)).not.toContain(segment);
      expect(segments(on)).toContain(segment);
    }
  );

  it('closes gated acts while retaining the published News archive door', () => {
    // A flag is named after its capability (`<capability>_enabled`). With every
    // ceiling on and every one of those capabilities switched off by the
    // operator, only ungated destinations and the News record remain. The
    // News API always mounts passive records; disabling it removes new acts.
    // Any other destination added without its door still fails this oracle.
    const gated = DASHBOARD_DESTINATIONS.flatMap(d => (d.feature ? [d.feature] : []));
    const everythingOff = Object.fromEntries(
      gated.map(flag => [flag.replace(/_enabled$/, ''), { enabled: false, family: 'work' }])
    );
    const records = DASHBOARD_DESTINATIONS.filter(
      d => d.feature === undefined || d.segment === 'news'
    ).map(d => d.segment);

    expect(gated.length).toBeGreaterThan(0);
    expect(segments(config(CEILINGS, everythingOff))).toEqual(records);
    expect(segments(config({ ...CEILINGS, news_enabled: false }, everythingOff))).toEqual(records);
  });

  it('falls back to the deployment ceiling when the map does not carry a capability', () => {
    // An older API publishes no capability map: the ceiling is all there is.
    expect(segments(config(CEILINGS, {}))).toEqual(EVERYTHING);
    expect(
      segments(config({ ...CEILINGS, workbench_enabled: false, sms_enabled: false }, {}))
    ).not.toContain('sms');
    expect(segments(config({ ...CEILINGS, meetings_enabled: false }, {}))).not.toContain(
      'meetings'
    );
    expect(segments(config({ ...CEILINGS, rag_spaces_enabled: false }, {}))).not.toContain(
      'spaces'
    );
  });

  it('offers nothing gated before the configuration answers', () => {
    const ungated = DASHBOARD_DESTINATIONS.filter(d => d.feature === undefined).map(d => d.segment);

    expect(segments(null)).toEqual(ungated);
    expect(segments(undefined)).toEqual(ungated);
  });
});

/** The members of the practice rubric the row offers, or null without the rubric. */
function personalGrowth(entries: readonly DashboardNavEntry[]): string[] | null {
  const group = entries.find(entry => entry.kind === 'group' && entry.group.id === 'training');
  if (group?.kind !== 'group') return null;
  return [...group.destinations.map(d => d.segment), ...group.settingsSections];
}

describe('offeredNavEntries (owner, 2026-11-20)', () => {
  it('offers the whole group where the instance offers every member', () => {
    const everything = appConfigFixture({
      features: { theatre_enabled: true, language_quarter_enabled: true, habits_enabled: true },
    });

    expect(personalGrowth(offeredNavEntries(everything, false))).toEqual([
      'focus',
      'theatre',
      'language',
      'health',
    ]);
  });

  it('keeps habits out of the practice menu regardless of its availability', () => {
    // Habits are a record under the deployment flag (ADR-214, ADR-280): the
    // operator's switch keeps them readable, the absent flag does not.
    const unmounted = appConfigFixture({ features: { habits_enabled: false } });
    const switchedOff = appConfigFixture({
      features: { habits_enabled: true },
      capabilities: { habits: { enabled: false, family: 'personal' } },
    });

    expect(personalGrowth(offeredNavEntries(unmounted, false))).not.toContain('habits');
    expect(personalGrowth(offeredNavEntries(switchedOff, false))).not.toContain('habits');
  });

  it('withdraws a page of the group whose capability the operator switched off', () => {
    const switchedOff = appConfigFixture({
      features: { theatre_enabled: true, language_quarter_enabled: true },
      capabilities: { theatre: { enabled: false, family: 'personal' } },
    });

    const members = personalGrowth(offeredNavEntries(switchedOff, false));
    expect(members).not.toContain('theatre');
    expect(members).toContain('language');
  });

  it('keeps the doors every account has before the configuration answers', () => {
    // Focus and the health data are not gated.
    expect(personalGrowth(offeredNavEntries(null, false))).toEqual(['focus', 'health']);
  });

  it('reads the destinations of the row from offeredDestinations', () => {
    // Two doors in every rubric: a rubric of one door would stand in the row as that door.
    const config = appConfigFixture({
      features: {
        meetings_enabled: true,
        workboard_enabled: true,
        media_enabled: true,
        world_enabled: true,
      },
    });
    const row = offeredNavEntries(config, false).flatMap(entry =>
      entry.kind === 'destination' ? [entry.destination.segment] : []
    );

    expect(row).toEqual(
      offeredDestinations(config)
        .filter(destination => destination.group === undefined)
        .map(destination => destination.segment)
    );
  });

  it('draws a rubric of one door as that door (owner, 2026-12-01)', () => {
    const config = appConfigFixture({ features: { meetings_enabled: true } });
    const row = offeredNavEntries(config, false);
    const kinds = row.map(entry =>
      entry.kind === 'group' ? `group:${entry.group.id}` : entry.destination.segment
    );

    // The weather alone informs here, the meetings alone document: two doors, no menu.
    expect(kinds).toContain('weather');
    expect(kinds).toContain('meetings');
    expect(kinds).not.toContain('group:inform');
    expect(kinds).not.toContain('group:document');
    expect(kinds).toContain('group:training');
  });
});
