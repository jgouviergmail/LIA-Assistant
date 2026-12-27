/**
 * Settings quick search — the index, its gates and its matching.
 *
 * Three classes of assertion, deliberately separated:
 *
 *  1. the METADATA describes the page it claims to describe — every key
 *     resolves in the six locales, every key is the one the component really
 *     calls, every group is the group the page puts the section in. A table
 *     that drifts is a search that lies about where things are;
 *  2. the GATES are each section's door: the pane mounts nothing a decidable
 *     gate rules out. Over-filtering is the failure mode nobody notices — a
 *     section still readable would be listed nowhere — so a gate names a
 *     capability only where the switch closes every route of the section;
 *  3. the MATCHING, checked twice — once against a stub translator, so the
 *     ranking rules are pinned independently of any wording, and once against
 *     the REAL six dictionaries, so the recall claims ("mot de passe finds
 *     Strong authentication") are measured rather than asserted.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { describe, it, expect } from 'vitest';

import deDict from '../../../locales/de/translation.json';
import enDict from '../../../locales/en/translation.json';
import esDict from '../../../locales/es/translation.json';
import frDict from '../../../locales/fr/translation.json';
import itDict from '../../../locales/it/translation.json';
import zhDict from '../../../locales/zh/translation.json';
import {
  buildSettingsSearchIndex,
  isSectionAvailable,
  matchSettingsSections,
  SETTINGS_SEARCH_META,
  type SettingsSearchAvailability,
  type SettingsTranslate,
} from '../settings-search';
import { SETTINGS_SECTIONS, type SettingsSectionToken } from '../settings-sections';
import { SRC } from './helpers/settings-page-source';

const LOCALES = { en: enDict, fr: frDict, de: deDict, es: esDict, it: itDict, zh: zhDict } as const;
type LocaleCode = keyof typeof LOCALES;

const TOKENS = Object.keys(SETTINGS_SECTIONS) as SettingsSectionToken[];

/** Everything present: the baseline the gate tests deviate from one field at a time. */
const ALL_AVAILABLE: SettingsSearchAvailability = {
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
  avatarEnabled: true,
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
  debugUserAccess: true,
  livedIn: true,
};

function resolve(dictionary: unknown, path: string): unknown {
  return path.split('.').reduce<unknown>((node, part) => {
    if (node && typeof node === 'object' && part in (node as Record<string, unknown>)) {
      return (node as Record<string, unknown>)[part];
    }
    return undefined;
  }, dictionary);
}

/** A translator backed by a real locale file — missing keys surface as the key. */
function translatorFor(locale: LocaleCode): SettingsTranslate {
  return key => {
    const value = resolve(LOCALES[locale], key);
    return typeof value === 'string' ? value : key;
  };
}

/** A translator that echoes the key, so tests can pin ranking without wording. */
const echo: SettingsTranslate = key => key;

describe('SETTINGS_SEARCH_META — describes the page it claims to describe', () => {
  it('covers every deep-link token exactly once', () => {
    // The type already forbids a missing entry; this catches the reverse, an
    // entry left behind by a token that was removed.
    expect(Object.keys(SETTINGS_SEARCH_META).sort()).toEqual([...TOKENS].sort());
    // 30 at ADR-172, +1 chat-shortcuts (UX Actions program, SLASH admin lot),
    // +1 peer-connections (peers program, Lot 2), +1 haptics (its own sensory
    // control — `prefers-reduced-motion` is about animation, not touch),
    // +1 habits (learned-habits control surface, ADR-214),
    // +1 plugins (Agent Plugins install/uninstall section, ADR-225),
    // +15 administration sections (phase 2 of ADR-172, master-detail program).
    // The document-generation toggle (ADR-226) was removed 2026-08-18: the
    // owner judged the per-user opt-in not useful (admin capability only).
    // 51 since the expressive-eyes style picker joined Personalization
    // (2026-08-20). 52 since the location cascade left the Google Places
    // connector card for its own Personalization section (2026-08-27).
    // 53 since the admin platform-health section (self-diagnostics spec
    // 2026-08-27) joined Administration / System.
    // 54 since the meetings section (ADR-258) joined Features / Extensions &
    // Data (2026-09-02).
    // 57 since the workboard section joined Features / Extensions & Data
    // (ADR-276): it was the board's only door then, D16 giving it no header slot.
    // 56 since the reminders section joined Features / Automation & Tracking
    // (2026-09-06): reminders can repeat, and a schedule someone configured
    // once must be visible and changeable without asking for it in prose.
    // 58 since « my shortcuts » joined Preferences / Personalization
    // (ADR-277, 2026-09-09): the picker of the sections the floating dock
    // shows on every screen.
    // 60 since the phone identity joined Preferences / Connections & Integrations
    // (ADR-279, 2026-09-10): the images, documents and screenshots LIA
    // produced used to live in the conversation that produced them and
    // nowhere else.
    // 61 since the sandbox network section joined Features / Extensions & Data
    // (ADR-298, 2026-09-18): what a script may reach without asking, and the
    // permissions the person gave from a chat question.
    // 62 since the live mode section joined Preferences / Voice & Media
    // (ADR-299, 2026-09-18): the live connector's model, voice and thinking
    // level, and the four conversation reflexes.
    // 63 since the usage preferences joined Preferences / Personalization
    // (ADR-311, 2026-09-24): the exchange rhythm the ReAct loop shapes its
    // prompt for, frequent or occasional.
    // 64 since the radio section joined Preferences / Voice & Media
    // (ADR-324, 2026-09-26): what the personal radio talks about, its
    // voices, and how a session listens.
    // 65 since native JEV routing joined Administration / AI & Connectors.
    // 66 since the font size joined Preferences / Personalization
    // (2026-09-29), right after the font family: the interface text size,
    // with a preview and a cap that follows the screen width.
    // 67: personal speaking-avatar settings, independently gated from Live.
    // 68 since the voice library joined Administration / AI & Connectors
    // (ADR-345, 2026-10-14): the instance's Fish Audio voices — clone,
    // design, rename, delete.
    // 69: Mes SMS follows Meetings, gated by the SMS platform capability.
    // 70: personal proactive discussions retain their controls with production off.
    // 69 again (owner, 2026-11-11): the workboard's section left the settings —
    // the board is a destination of the header and its figures stand above
    // its own filters.
    // 70 (ADR-383): the writing style LIA learned from the sent mail, beside the memories.
    // 71 (2026-11-13): « Documents » joined Preferences / Voice & Media, next to
    // image generation — whether LIA illustrates the documents it creates and
    // animates the decks.
    // 72 (2026-11-20): « Weather alerts » joined Features / Automation & Tracking,
    // the person's thresholds on their places' weather and the official level
    // they want to hear from.
    // 73 (2026-11-25, L10c): « Inbox analysis » joined Features / Automation & Tracking,
    // the switches of the panel above the Tools' mailbox behind a second door.
    // 74 (2026-11-26): « Media » joined Preferences / Voice & Media, beside the radio:
    // the country of the TV guide and the cinema, the opening views, the favourite channels.
    // 75: News sources, topics, collection frequency and optional AI choices.
    // 76 (2026-12-04, ADR-046 amendment): « Job agenda » joined the administration,
    // every background job, how often, and when it runs next.
    // 77 (2026-12-07, ADR-403): « Sites where LIA stays signed in » joined Features /
    // Extensions & Data, beside the sandbox network: what the browser keeps for the person.
    // 78 (2026-12-08, ADR-408): « Operations » joined Administration / System: the Claude
    // CLI's credential, each declared host's state and the journal of what was run.
    // 79 (2026-12-11, ADR-418): « Permissions » joined Preferences / Security: what LIA
    // does without asking, act by act and target by target, listed and revocable.
    // 80 (2026-12-11, spec 2026-11-29): « External access (API) » joined Preferences, beside
    // the channels: the person's keys for their own devices, listed and revocable.
    // 81 (2026-12-11, ADR-419): « Vault » joined Preferences / Security, beside the
    // permissions: the site logins the person keeps for LIA to sign in with, sealed.
    // 82 (2026-12-14, ADR-422): « Feed » joined Preferences / Notifications, after the
    // external access: its interval, its depth, the kinds it shows and the cards removed.
    // 82 again (owner, 2026-12-18): the knowledge spaces' section left the settings —
    // their page is a destination of the header and was already the same screen.
    // 84 (2026-12-25, spec 2026-12-22): « Autonomous accounts » joined Administration /
    // Users & Access, the accounts a model lives in; and « The model's notebook » joined
    // Features / Identity & Memory, offered to such an account alone.
    expect(TOKENS).toHaveLength(84);
  });

  it.each(Object.keys(LOCALES) as LocaleCode[])(
    'resolves every title, description and keyword list in %s',
    locale => {
      const missing: string[] = [];
      for (const token of TOKENS) {
        const meta = SETTINGS_SEARCH_META[token];
        for (const key of [meta.titleKey, meta.descriptionKey, meta.keywordsKey]) {
          const value = resolve(LOCALES[locale], key);
          if (typeof value !== 'string' || !value.trim()) missing.push(`${token} → ${key}`);
        }
        const groupLabel = resolve(LOCALES[locale], `settings.groups.${meta.group}`);
        if (typeof groupLabel !== 'string' || !groupLabel.trim()) {
          missing.push(`${token} → settings.groups.${meta.group}`);
        }
      }
      // A missing key does not crash i18next: it prints the key. Search results
      // would then read "settings.theme.title" — visible, and green everywhere
      // else. Same failure mode `i18n-key-placement.guard.test.ts` exists for,
      // covered here by the table instead of a hand-maintained list.
      expect(missing, `${locale}: unresolved i18n keys\n  ${missing.join('\n  ')}`).toEqual([]);
    }
  );

  it('never gives two sections the same title in the same tab', () => {
    // Two identical rows in one tab are indistinguishable. Across tabs they are
    // fine — the row shows the tab — which is exactly the case of "Debug Panel"
    // (Preferences) versus the admin debug section (Administration).
    const seen = new Map<string, string>();
    const clashes: string[] = [];
    for (const token of TOKENS) {
      const meta = SETTINGS_SEARCH_META[token];
      const label = `${SETTINGS_SECTIONS[token].tab}/${translatorFor('en')(meta.titleKey)}`;
      const previous = seen.get(label);
      if (previous) clashes.push(`${previous} and ${token} both render "${label}"`);
      seen.set(label, token);
    }
    expect(clashes).toEqual([]);
  });

  /**
   * The i18n keys must be the ones the COMPONENT calls.
   *
   * Both sides exist independently: the meta table for the search row, the
   * component for the section header. If they drift, the search names a section
   * something the page never shows — no crash, no failing key, just a result
   * the user cannot reconcile with what they land on.
   */
  // Map value = the file whose source really calls `t()` when `declaredIn` is a
  // thin wrapper (the admin export renders `ConsumptionExportSection`, where
  // both the prefix literal and the `t()` calls live); `null` = `declaredIn`.
  const INTERPOLATED_KEY_TOKENS: ReadonlyMap<string, string | null> = new Map([
    ['user-consumption-export', null],
    ['admin-consumption-export', 'components/settings/ConsumptionExportSection.tsx'],
  ]);

  it.each(TOKENS)('%s uses the same i18n keys as its component', token => {
    const meta = SETTINGS_SEARCH_META[token];
    const sourceFile = INTERPOLATED_KEY_TOKENS.get(token) ?? SETTINGS_SECTIONS[token].declaredIn;
    // Prettier wraps a long `t('key', 'fallback')` call onto three lines, so
    // the key stops following `t(` in the raw text. Collapsing the whitespace
    // right after `t(` keeps the assertion strict about the CALL — a key merely
    // mentioned in a comment still does not count — without being a formatting
    // assertion in disguise.
    const source = readFileSync(join(SRC, sourceFile), 'utf8').replace(/\bt\(\s+/g, 't(');

    for (const key of [meta.titleKey, meta.descriptionKey]) {
      if (INTERPOLATED_KEY_TOKENS.has(token)) {
        // `ConsumptionExportSection` builds its keys from a `mode`-indexed
        // prefix (`t(\`${i18n}.title\`)`), so only the prefix is a literal.
        // Enumerated, like the sibling guard's computed-value hatch: a blanket
        // "prefix is enough" rule would relax the check for every section.
        const prefix = key.slice(0, key.lastIndexOf('.'));
        expect(
          source.includes(`'${prefix}'`),
          `${token}: ${sourceFile} never mentions the prefix '${prefix}'`
        ).toBe(true);
        continue;
      }
      expect(
        source.includes(`t('${key}'`),
        `${token}: ${sourceFile} does not call t('${key}')`
      ).toBe(true);
    }
  });

  // The former "group the page puts it in" check died with the hand-written
  // layouts: the master-detail shell renders its group headings FROM this
  // table (`buildSettingsShellModel`), so the group cannot be declared twice.

  it('marks as runtime exactly the sections that can vanish', () => {
    // Pinned so that turning a gate into `runtime` — which silently disables
    // filtering for that section — is a deliberate, reviewed edit.
    const runtime = TOKENS.filter(token => SETTINGS_SEARCH_META[token].gate.kind === 'runtime');
    expect(runtime.sort()).toEqual(
      [
        'admin-mcp-servers',
        'briefing-grid',
        'heartbeat',
        'meetings',
        'security-auth',
        'security-export',
        'sms',
        'telephony-calls',
        'telephony-identity',
      ].sort()
    );
  });

  it('gives every runtime gate a written reason', () => {
    for (const token of TOKENS) {
      const gate = SETTINGS_SEARCH_META[token].gate;
      if (gate.kind !== 'runtime') continue;
      expect(gate.reason.length, `${token}: empty reason`).toBeGreaterThan(10);
    }
  });
});

describe('isSectionAvailable', () => {
  it('keeps always-on sections', () => {
    expect(isSectionAvailable({ kind: 'always' }, ALL_AVAILABLE)).toBe(true);
  });

  it('follows the instance flag both ways', () => {
    const gate = { kind: 'instanceFlag', flag: 'openLoopsEnabled' } as const;
    expect(isSectionAvailable(gate, ALL_AVAILABLE)).toBe(true);
    expect(isSectionAvailable(gate, { ...ALL_AVAILABLE, openLoopsEnabled: false })).toBe(false);
  });

  it('shows the user debug panel only to a non-superuser who was granted access', () => {
    const gate = { kind: 'userDebugPanel' } as const;
    expect(isSectionAvailable(gate, ALL_AVAILABLE)).toBe(true);
    // A superuser gets the admin debug section in another tab; the page does not
    // render this one for them at all.
    expect(isSectionAvailable(gate, { ...ALL_AVAILABLE, isSuperuser: true })).toBe(false);
    expect(isSectionAvailable(gate, { ...ALL_AVAILABLE, debugUserAccess: false })).toBe(false);
  });

  it('shows the notebook only to an account a model lives in', () => {
    const gate = { kind: 'livedIn' } as const;
    expect(isSectionAvailable(gate, ALL_AVAILABLE)).toBe(true);
    expect(isSectionAvailable(gate, { ...ALL_AVAILABLE, livedIn: false })).toBe(false);
  });

  it('keeps runtime-gated sections, because absence is not knowable here', () => {
    // The inactive tab is unmounted, so nothing can observe what it would
    // render. Dropping these would turn "empty today" into "does not exist".
    expect(isSectionAvailable({ kind: 'runtime', reason: 'x' }, ALL_AVAILABLE)).toBe(true);
  });

  it('rules a runtime-gated section out where its capability is closed', () => {
    // What IS knowable here: a router that refuses every route under the
    // switch. « Empty today » stays undecidable, « closed » does not.
    const gate = { kind: 'runtime', reason: 'x', flag: 'telephonyEnabled' } as const;

    expect(isSectionAvailable(gate, ALL_AVAILABLE)).toBe(true);
    expect(isSectionAvailable(gate, { ...ALL_AVAILABLE, telephonyEnabled: false })).toBe(false);
  });

  it('follows the device for a section only some devices can offer', () => {
    const gate = { kind: 'deviceHaptics' } as const;

    expect(isSectionAvailable(gate, ALL_AVAILABLE)).toBe(true);
    expect(isSectionAvailable(gate, { ...ALL_AVAILABLE, hapticsSupported: false })).toBe(false);
  });

  it('reserves administration sections for superusers', () => {
    const gate = { kind: 'superuser' } as const;
    expect(isSectionAvailable(gate, ALL_AVAILABLE)).toBe(false);
    expect(isSectionAvailable(gate, { ...ALL_AVAILABLE, isSuperuser: true })).toBe(true);
  });

  it('holds an administration section of a capability to that capability too', () => {
    // The administrator who switched the skills off is the one who would open
    // « System skills » on a refusal: both conditions, never one.
    const gate = { kind: 'superuser', flag: 'skillsEnabled' } as const;
    const admin = { ...ALL_AVAILABLE, isSuperuser: true };

    expect(isSectionAvailable(gate, ALL_AVAILABLE)).toBe(false);
    expect(isSectionAvailable(gate, admin)).toBe(true);
    expect(isSectionAvailable(gate, { ...admin, skillsEnabled: false })).toBe(false);
  });
});

/**
 * Every route of these routers refuses once the operator switched the
 * capability off, reads included (`capability_dependencies` on the ROUTER):
 * the section can show nothing but that refusal. The index gate is the
 * section's door — the pane mounts nothing the gate rules out — so the
 * section is absent from the rail, the overview, the search, the shortcuts
 * picker and the world's catalogue at once.
 */
describe('a section whose routes the operator can close is behind its capability', () => {
  const SECTION_FLAGS = [
    ['channels', 'channelsEnabled'],
    ['psyche', 'psycheEnabled'],
    ['journals', 'journalsEnabled'],
    ['skills', 'skillsEnabled'],
    ['mcp-servers', 'mcpEnabled'],
    ['image-generation', 'imageGenerationEnabled'],
    ['telephony-identity', 'telephonyEnabled'],
    ['telephony-calls', 'telephonyEnabled'],
  ] as const;
  const ADMIN_SECTION_FLAGS = [
    ['admin-skills', 'skillsEnabled'],
    ['rag-spaces-admin', 'ragSpacesEnabled'],
    ['admin-residents', 'residentEnabled'],
  ] as const;

  it.each(SECTION_FLAGS)('%s is listed only where %s says so', (token, flag) => {
    const listed = (availability: SettingsSearchAvailability) =>
      buildSettingsSearchIndex(echo, availability).map(entry => entry.token);

    expect(listed(ALL_AVAILABLE)).toContain(token);
    expect(listed({ ...ALL_AVAILABLE, [flag]: false })).not.toContain(token);
  });

  it.each(ADMIN_SECTION_FLAGS)('%s needs a superuser AND %s', (token, flag) => {
    const admin = { ...ALL_AVAILABLE, isSuperuser: true };
    const listed = (availability: SettingsSearchAvailability) =>
      buildSettingsSearchIndex(echo, availability).map(entry => entry.token);

    expect(listed(admin)).toContain(token);
    expect(listed({ ...admin, [flag]: false })).not.toContain(token);
    expect(listed(ALL_AVAILABLE)).not.toContain(token);
  });

  it('closes one capability at a time: its sections go, the others stay', () => {
    const admin = { ...ALL_AVAILABLE, isSuperuser: true };
    const every = buildSettingsSearchIndex(echo, admin).map(entry => entry.token);

    const without = buildSettingsSearchIndex(echo, { ...admin, skillsEnabled: false }).map(
      entry => entry.token
    );

    expect(every.filter(token => !without.includes(token)).sort()).toEqual([
      'admin-skills',
      'skills',
    ]);
  });

  it('closes telephony whole: the number and the history go, the connectors stay', () => {
    const listed = (availability: SettingsSearchAvailability) =>
      buildSettingsSearchIndex(echo, availability).map(entry => entry.token);
    const every = listed(ALL_AVAILABLE);

    const without = listed({ ...ALL_AVAILABLE, telephonyEnabled: false });

    expect(every.filter(token => !without.includes(token)).sort()).toEqual([
      'telephony-calls',
      'telephony-identity',
    ]);
    expect(without).toContain('connectors');
  });

  it('keeps the call history undecidable where telephony is offered', () => {
    // No call placed yet: the section renders nothing, and nothing here can
    // know it. The capability is the part of its absence the index can read.
    expect(SETTINGS_SEARCH_META['telephony-calls'].gate).toMatchObject({
      kind: 'runtime',
      flag: 'telephonyEnabled',
    });
  });

  it('keeps the phone number undecidable too: under the switch it shows a stored number alone', () => {
    // The number is a record (ADR-280): the section stays where telephony is
    // mounted, and renders nothing when the switch is off and no number is kept.
    expect(SETTINGS_SEARCH_META['telephony-identity'].gate).toMatchObject({
      kind: 'runtime',
      flag: 'telephonyEnabled',
    });
  });

  it('leaves the voices of the assistant listed: their route is open under the switch', () => {
    // `/voice/lia-voices` stays readable whatever the speech switches say and
    // tells the page whether LIA speaks: the section is no door of a capability.
    expect(SETTINGS_SEARCH_META['voice-mode'].gate.kind).toBe('always');
  });

  it('leaves the instance MCP servers listed: their routes are not closed by the switch', () => {
    // `/mcp/admin-servers` carries no capability dependency: the per-account
    // toggles stay readable, and the section vanishes by itself where the
    // instance declares no server.
    expect(SETTINGS_SEARCH_META['admin-mcp-servers'].gate.kind).toBe('runtime');
  });
});

describe('a section only some devices can offer', () => {
  it('lists the haptic feedback only where the device can vibrate', () => {
    // iOS WebKit does not implement the Vibration API: the section rendered nothing
    // there while the rail, the overview, the search and the picker listed it.
    const listed = (availability: SettingsSearchAvailability) =>
      buildSettingsSearchIndex(echo, availability).map(entry => entry.token);

    expect(SETTINGS_SEARCH_META.haptics.gate).toEqual({ kind: 'deviceHaptics' });
    const everywhere = listed(ALL_AVAILABLE);
    const withoutVibration = listed({ ...ALL_AVAILABLE, hapticsSupported: false });

    expect(everywhere).toContain('haptics');
    // The device rules out its own section, and nothing else.
    expect(everywhere.filter(token => !withoutVibration.includes(token))).toEqual(['haptics']);
  });
});

describe('buildSettingsSearchIndex', () => {
  /** What a regular account can ever see: everything outside the admin tab. */
  const USER_TOKENS = TOKENS.filter(token => SETTINGS_SECTIONS[token].tab !== 'administration');

  it('returns every available section, in page order', () => {
    const index = buildSettingsSearchIndex(echo, ALL_AVAILABLE);
    expect(index.map(entry => entry.token)).toEqual(USER_TOKENS);
  });

  it('adds the administration sections for a superuser, still in page order', () => {
    // The whole table minus `debug-panel`, which the page renders in the
    // NON-superuser layout only. Order is the table's — the tie-break contract.
    const index = buildSettingsSearchIndex(echo, { ...ALL_AVAILABLE, isSuperuser: true });
    expect(index.map(entry => entry.token)).toEqual(TOKENS.filter(t => t !== 'debug-panel'));
    expect(index.map(entry => entry.token)).toContain('admin-users');
  });

  it('drops a section whose instance flag is off', () => {
    const index = buildSettingsSearchIndex(echo, { ...ALL_AVAILABLE, openLoopsEnabled: false });
    expect(index.map(entry => entry.token)).not.toContain('open-loops');
    expect(index).toHaveLength(USER_TOKENS.length - 1);
  });

  it('drops the user debug panel for a superuser', () => {
    const index = buildSettingsSearchIndex(echo, { ...ALL_AVAILABLE, isSuperuser: true });
    expect(index.map(entry => entry.token)).not.toContain('debug-panel');
  });

  it('keeps the sections that may legitimately be absent on arrival', () => {
    // They cannot be filtered out — nothing here can observe the other tab —
    // so the contract is that they are PRESENT in the index; the page tells the
    // reader if the destination turns out not to exist.
    const tokens = buildSettingsSearchIndex(echo, ALL_AVAILABLE).map(entry => entry.token);
    expect(tokens).toContain('telephony-calls');
    expect(tokens).toContain('heartbeat');
    expect(tokens).toContain('security-auth');
  });

  it('folds the group heading into the keyword tier', () => {
    // "Security" is the only word the three security sections share; none of
    // their titles or descriptions contains it.
    const index = buildSettingsSearchIndex(translatorFor('en'), ALL_AVAILABLE);
    const auth = index.find(entry => entry.token === 'security-auth');
    expect(auth?.normalizedKeywords).toContain('security');
  });

  it('rebuilds in the language it is given', () => {
    const fr = buildSettingsSearchIndex(translatorFor('fr'), ALL_AVAILABLE);
    const en = buildSettingsSearchIndex(translatorFor('en'), ALL_AVAILABLE);
    expect(fr.find(entry => entry.token === 'theme')?.title).toBe('Apparence');
    expect(en.find(entry => entry.token === 'theme')?.title).toBe('Appearance');
  });
});

describe('matchSettingsSections — ranking', () => {
  const index = buildSettingsSearchIndex(translatorFor('en'), ALL_AVAILABLE);

  it('returns nothing for an empty or blank query', () => {
    expect(matchSettingsSections(index, '')).toEqual([]);
    expect(matchSettingsSections(index, '   ')).toEqual([]);
    expect(matchSettingsSections(index, '\t\n')).toEqual([]);
  });

  it('puts a title-prefix match above a title-substring match', () => {
    const results = matchSettingsSections(index, 'my');
    // "My devices" and "My Connectors" start with it; "Knowledge Spaces (RAG)"
    // does not contain it at all.
    expect(results[0].title.toLowerCase().startsWith('my')).toBe(true);
    const prefixScore = results[0].score;
    const later = results.find(result => !result.title.toLowerCase().startsWith('my'));
    if (later) expect(later.score).toBeLessThan(prefixScore);
  });

  it('ranks title above keywords above description', () => {
    const results = matchSettingsSections(index, 'notification');
    const tiers = results.map(result => result.matchedIn);
    // Whatever the corpus, the sequence of tiers must be non-increasing.
    const order = { title: 3, keywords: 2, description: 1 } as const;
    for (let i = 1; i < tiers.length; i++) {
      expect(order[tiers[i]], `tier regression at ${i}: ${tiers.join(' > ')}`).toBeLessThanOrEqual(
        order[tiers[i - 1]]
      );
    }
  });

  it('breaks ties in page order', () => {
    const results = matchSettingsSections(index, 'security');
    const positions = results
      .filter(result => result.score === results[0].score)
      .map(result => TOKENS.indexOf(result.token));
    expect(positions).toEqual([...positions].sort((left, right) => left - right));
  });

  it('reports where the match came from, so the row can explain itself', () => {
    const [byTitle] = matchSettingsSections(index, 'timezone');
    expect(byTitle.matchedIn).toBe('title');
    const [byKeyword] = matchSettingsSections(index, 'totp');
    expect(byKeyword.token).toBe('security-auth');
    expect(byKeyword.matchedIn).toBe('keywords');
  });

  it('finds every word of a query, whatever the order', () => {
    // "push notifications" is the title; typing it reversed must still work,
    // otherwise word order is a hidden syntax rule.
    const reversed = matchSettingsSections(index, 'push notification');
    expect(reversed.map(result => result.token)).toContain('notifications');
  });

  it('never truncates the result list', () => {
    // A very common word: whatever it matches, all of it comes back. A silent
    // top-N would read as "nothing else matches".
    const all = matchSettingsSections(index, 'e');
    const manual = index.filter(entry =>
      `${entry.normalizedTitle} ${entry.normalizedKeywords} ${entry.normalizedDescription}`.includes(
        'e'
      )
    );
    expect(all.length).toBe(manual.length);
  });

  it('cannot return a section that was gated out', () => {
    const gated = buildSettingsSearchIndex(echo, { ...ALL_AVAILABLE, openLoopsEnabled: false });
    expect(matchSettingsSections(gated, 'open-loops')).toEqual([]);
  });
});

describe('matchSettingsSections — recall in the six languages', () => {
  /**
   * Each row is a claim about what a reader can find by typing what they think
   * the setting is called. Measured against the real dictionaries: before the
   * keyword lists existed, "sombre", "2FA", "TOTP" and "RGPD" matched nothing
   * at all.
   */
  const CLAIMS: ReadonlyArray<[LocaleCode, string, SettingsSectionToken]> = [
    // The thirteen sections the 17-token table used to miss.
    ['fr', 'thème', 'theme'],
    ['fr', 'langue', 'language'],
    ['fr', 'fuseau horaire', 'timezone'],
    ['fr', 'police', 'font'],
    ['fr', 'mot de passe', 'security-auth'],
    ['fr', 'mes appareils', 'security-devices'],
    ['fr', 'exporter mes données', 'security-export'],
    // Synonyms and acronyms — the whole point of the keyword lists.
    ['fr', 'sombre', 'theme'],
    ['fr', '2FA', 'security-auth'],
    ['fr', 'RGPD', 'security-export'],
    ['fr', 'cron', 'scheduled-actions'],
    ['fr', 'micro', 'voice-mode'],
    // Accent- and apostrophe-insensitivity, typed the way a keyboard emits it.
    ['fr', 'theme', 'theme'],
    ['fr', 'THÈME', 'theme'],
    ['fr', "d'authentification", 'security-auth'],
    ['fr', 'securite', 'security-auth'],
    ['en', 'dark mode', 'theme'],
    ['en', 'password', 'security-auth'],
    ['en', 'gdpr', 'security-export'],
    ['en', 'timezone', 'timezone'],
    ['de', 'Passwort', 'security-auth'],
    ['de', 'Dunkelmodus', 'theme'],
    ['de', 'DSGVO', 'security-export'],
    ['de', 'Zeitzone', 'timezone'],
    ['es', 'contraseña', 'security-auth'],
    ['es', 'modo oscuro', 'theme'],
    ['es', 'zona horaria', 'timezone'],
    ['it', 'password', 'security-auth'],
    ['it', 'modalità scura', 'theme'],
    ['it', 'fuso', 'timezone'],
    ['zh', '主题', 'theme'],
    ['zh', '密码', 'security-auth'],
    ['zh', '时区', 'timezone'],
    ['zh', '语言', 'language'],
    // ntfy lives in the notifications section (ADR-391): a reader looks for it by its name
    // or by what it spares them.
    ['en', 'ntfy', 'notifications'],
    ['fr', 'ntfy', 'notifications'],
    ['fr', 'sans Google', 'notifications'],
    ['de', 'ohne Google', 'notifications'],
    ['es', 'sin Google', 'notifications'],
    ['it', 'senza Google', 'notifications'],
    ['zh', 'ntfy', 'notifications'],
  ];

  const indexes = Object.fromEntries(
    (Object.keys(LOCALES) as LocaleCode[]).map(locale => [
      locale,
      buildSettingsSearchIndex(translatorFor(locale), ALL_AVAILABLE),
    ])
  ) as Record<LocaleCode, ReturnType<typeof buildSettingsSearchIndex>>;

  it.each(CLAIMS)('%s: "%s" finds %s', (locale, query, expected) => {
    const results = matchSettingsSections(indexes[locale], query);
    expect(
      results.map(result => result.token),
      `${locale}: "${query}" returned [${results.map(r => r.token).join(', ')}]`
    ).toContain(expected);
  });

  it.each(Object.keys(LOCALES) as LocaleCode[])(
    'every section of the %s index is reachable by its own title',
    locale => {
      // The floor nobody should ever fall through: whatever else fails, typing
      // a section's exact title must find it.
      const index = indexes[locale];
      const unreachable = index
        .filter(
          entry => !matchSettingsSections(index, entry.title).some(r => r.token === entry.token)
        )
        .map(entry => `${entry.token} ("${entry.title}")`);
      expect(unreachable, `unreachable by title: ${unreachable.join(', ')}`).toEqual([]);
    }
  );

  it('does not answer a query that matches nothing', () => {
    expect(matchSettingsSections(indexes.fr, 'zzzqwerty')).toEqual([]);
  });
});

describe('the two MCP sections live with the other extensions', () => {
  it('sits in Features › Extensions & Data, beside plugins and skills', () => {
    // Moved out of Preferences › Connections & Integrations (2026-08-18): a
    // server that brings the assistant new tools extends it — it is not a
    // connection to a personal account the way Google or Microsoft is. Both
    // MCP sections therefore join the family they belong to (skills, plugins,
    // spaces). The tokens are unchanged: they are URL surface.
    for (const token of ['admin-mcp-servers', 'mcp-servers'] as const) {
      expect(SETTINGS_SEARCH_META[token].group).toBe('extensions_data');
      expect(SETTINGS_SECTIONS[token].tab).toBe('features');
    }
    expect(SETTINGS_SEARCH_META['mcp-servers'].group).toBe(SETTINGS_SEARCH_META.plugins.group);
  });

  it('is listed right after plugins, which bundles skills AND MCP servers', () => {
    // Page order is declared by SETTINGS_SECTIONS and breaks search score
    // ties, so "next to" has to be true of the table, not just of the group.
    const tokens = Object.keys(SETTINGS_SECTIONS);
    expect(tokens.slice(tokens.indexOf('plugins'), tokens.indexOf('plugins') + 3)).toEqual([
      'plugins',
      'admin-mcp-servers',
      'mcp-servers',
    ]);
  });
});

describe('renamed administration panes stay findable by their full name', () => {
  // The v3.4.0 label pass shortened three administration titles (audit V14,
  // AC-025): a natural query naming the pane in full must still land on it,
  // first — not on a neighbour that merely shares a word.
  const FIRST: ReadonlyArray<readonly [LocaleCode, string, SettingsSectionToken]> = [
    ['fr', 'administration des utilisateurs', 'admin-users'],
    ['fr', 'administration des limites', 'admin-usage-limits'],
    ['en', 'user administration', 'admin-users'],
    ['en', 'limits administration', 'admin-usage-limits'],
    ['de', 'Benutzerverwaltung', 'admin-users'],
    ['de', 'Limitverwaltung', 'admin-usage-limits'],
    ['es', 'administración de usuarios', 'admin-users'],
    ['es', 'administración de límites', 'admin-usage-limits'],
    ['it', 'amministrazione utenti', 'admin-users'],
    ['it', 'amministrazione dei limiti', 'admin-usage-limits'],
  ];
  // The person's own export answers « consumption export » just as well and
  // comes first in page order: the administration export must be offered,
  // not necessarily first.
  const FOUND: ReadonlyArray<readonly [LocaleCode, string]> = [
    ['fr', 'export des consommations'],
    ['en', 'consumption export'],
    ['es', 'exportación de consumo'],
    ['it', 'esportazione consumi'],
    ['zh', '消费数据导出'],
  ];
  const superuserIndex = (locale: LocaleCode) =>
    buildSettingsSearchIndex(translatorFor(locale), { ...ALL_AVAILABLE, isSuperuser: true });

  it.each(FIRST)('%s: « %s » lands on %s first', (locale, query, token) => {
    expect(matchSettingsSections(superuserIndex(locale), query)[0]?.token).toBe(token);
  });

  it.each(FOUND)('%s: « %s » offers the administration export', (locale, query) => {
    const tokens = matchSettingsSections(superuserIndex(locale), query).map(r => r.token);
    expect(tokens).toContain('admin-consumption-export');
  });

  it('still never offers them to a regular account', () => {
    const index = buildSettingsSearchIndex(translatorFor('fr'), ALL_AVAILABLE);
    const tokens = matchSettingsSections(index, 'administration des utilisateurs').map(
      result => result.token
    );
    expect(tokens).not.toContain('admin-users');
  });
});

describe('commitments live with the other Features sections', () => {
  it('is grouped under identity_memory, next to interests', () => {
    // Moved out of `personalization` (2026-08-02): a commitments ledger is a
    // capability, not a display preference — it now sits in the Features tab,
    // right after "Centres d'intérêt". The search index is what deep links and
    // the quick search read, so a section shown in one tab and indexed under
    // another sends the user to the wrong place.
    expect(SETTINGS_SEARCH_META['open-loops'].group).toBe('identity_memory');
    expect(SETTINGS_SEARCH_META['open-loops'].group).toBe(SETTINGS_SEARCH_META.interests.group);
  });
});
