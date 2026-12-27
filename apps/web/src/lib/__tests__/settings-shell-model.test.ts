/**
 * Shell model — what the rail and the overview render, derived, never declared.
 *
 * The master-detail rail groups sections by tab and by group heading, in page
 * order, filtered by the same availability gates as the search. All of that
 * already lives in `SETTINGS_SECTIONS` (order, tab) and `SETTINGS_SEARCH_META`
 * (group, gate): the model is a pure fold over the two tables, so there is no
 * third table to drift.
 */

import { describe, expect, it } from 'vitest';

import { buildSettingsShellModel } from '../settings-shell-model';
import { SETTINGS_SEARCH_META, type SettingsSearchAvailability } from '../settings-search';
import { SETTINGS_SECTIONS, type SettingsSectionToken } from '../settings-sections';

const ALL: SettingsSearchAvailability = {
  isSuperuser: false,
  openLoopsEnabled: true,
  habitsEnabled: true,
  weatherAlertsEnabled: true,
  mailAnalysisEnabled: true,
  peersEnabled: true,
  sandboxEgressEnabled: true,
  externalAccessEnabled: true,
  externalAudioAccessEnabled: true,
  browserEnabled: true,
  liveEnabled: true,
  radioEnabled: true,
  mediaEnabled: true,
  feedEnabled: true,
  newsEnabled: true,
  channelsEnabled: true,
  psycheEnabled: true,
  journalsEnabled: true,
  skillsEnabled: true,
  mcpEnabled: true,
  ragSpacesEnabled: true,
  imageGenerationEnabled: true,
  telephonyEnabled: true,
  residentEnabled: true,
  hapticsSupported: true,
  avatarEnabled: true,
  debugUserAccess: true,
  livedIn: true,
};

const TOKENS = Object.keys(SETTINGS_SECTIONS) as SettingsSectionToken[];

function flatTokens(model: ReturnType<typeof buildSettingsShellModel>): SettingsSectionToken[] {
  return model.flatMap(tab => tab.groups.flatMap(group => group.sections.map(s => s.token)));
}

describe('buildSettingsShellModel', () => {
  it('places avatar appearance immediately after LIA style in identity and memory', () => {
    const identity = buildSettingsShellModel(ALL)
      .find(tab => tab.tab === 'features')
      ?.groups.find(group => group.key === 'identity_memory');
    expect(identity?.sections.map(section => section.token).slice(0, 3)).toEqual([
      'personality',
      'eyes-style',
      'psyche',
    ]);
  });

  it('places LIA journal right after LIA psyche, beside the other entries about LIA', () => {
    const identity = buildSettingsShellModel(ALL)
      .find(tab => tab.tab === 'features')
      ?.groups.find(group => group.key === 'identity_memory');
    const tokens = identity?.sections.map(section => section.token) ?? [];
    const psyche = tokens.indexOf('psyche');
    expect(psyche).toBeGreaterThanOrEqual(0);
    expect(tokens[psyche + 1]).toBe('journals');
  });

  it('keeps page order and covers every available section for a regular user', () => {
    const model = buildSettingsShellModel(ALL);
    const expected = TOKENS.filter(token => SETTINGS_SECTIONS[token].tab !== 'administration');
    expect(flatTokens(model)).toEqual(expected);
  });

  it('shows two tabs to a regular user, three to a superuser', () => {
    expect(buildSettingsShellModel(ALL).map(tab => tab.tab)).toEqual(['preferences', 'features']);
    expect(buildSettingsShellModel({ ...ALL, isSuperuser: true }).map(tab => tab.tab)).toEqual([
      'preferences',
      'features',
      'administration',
    ]);
  });

  it('groups sections under the group the search meta declares, in order', () => {
    const model = buildSettingsShellModel(ALL);
    for (const tab of model) {
      for (const group of tab.groups) {
        expect(group.sections.length).toBeGreaterThan(0);
        for (const section of group.sections) {
          expect(SETTINGS_SEARCH_META[section.token].group).toBe(group.key);
        }
      }
    }
    // Order inside the preferences tab: personalization first, then the rest,
    // each group listed once (page order groups sections contiguously).
    const prefGroups = model[0].groups.map(group => group.key);
    expect(prefGroups[0]).toBe('personalization');
    expect(new Set(prefGroups).size).toBe(prefGroups.length);
  });

  // Owner request 2026-12-11: what LIA may reach on the network and the sign-ins it keeps are
  // part of the person's security, so both sections sit in that group, beside the vault.
  it('lists the skill permissions and the kept sign-ins under Security, in the Preferences tab', () => {
    const model = buildSettingsShellModel(ALL);
    const security = model
      .find(tab => tab.tab === 'preferences')
      ?.groups.find(group => group.key === 'security');
    expect(security?.sections.map(section => section.token)).toEqual([
      'security-auth',
      'security-devices',
      'security-export',
      'act-authorizations',
      'sandbox-egress',
      'vault',
      'browser-sign-ins',
    ]);

    const features = flatTokens(model.filter(tab => tab.tab === 'features'));
    expect(features).not.toContain('sandbox-egress');
    expect(features).not.toContain('browser-sign-ins');
  });

  it('drops them from Security, with no empty band, where the instance offers neither', () => {
    const model = buildSettingsShellModel({
      ...ALL,
      sandboxEgressEnabled: false,
      browserEnabled: false,
    });
    const security = model
      .find(tab => tab.tab === 'preferences')
      ?.groups.filter(group => group.key === 'security');
    expect(security).toHaveLength(1);
    expect(security?.[0].sections.map(section => section.token)).toEqual([
      'security-auth',
      'security-devices',
      'security-export',
      'act-authorizations',
      'vault',
    ]);
  });

  it('applies the availability gates — a gated section leaves its group', () => {
    const model = buildSettingsShellModel({ ...ALL, openLoopsEnabled: false });
    expect(flatTokens(model)).not.toContain('open-loops');
  });

  it('drops the user debug panel for a superuser, and the admin tab for everyone else', () => {
    const superuser = flatTokens(buildSettingsShellModel({ ...ALL, isSuperuser: true }));
    expect(superuser).not.toContain('debug-panel');
    expect(superuser).toContain('admin-users');
    expect(superuser).toContain('debug-settings');

    const regular = flatTokens(buildSettingsShellModel(ALL));
    expect(regular).toContain('debug-panel');
    expect(regular).not.toContain('admin-users');
  });

  it('exposes the title and description keys the sections themselves render', () => {
    const model = buildSettingsShellModel(ALL);
    const language = model[0].groups[0].sections[0];
    expect(language.token).toBe('language');
    expect(language.titleKey).toBe('settings.language.title');
    expect(language.descriptionKey).toBe('settings.language.description');
  });
});
