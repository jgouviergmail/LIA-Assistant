import { expect, it } from 'vitest';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import de from '../../../../locales/de/translation.json';
import es from '../../../../locales/es/translation.json';
import itLocale from '../../../../locales/it/translation.json';
import zh from '../../../../locales/zh/translation.json';
import type { AppConfig } from '@/hooks/useAppConfig';
import {
  activityAvailable,
  activityEntry,
  workspaceAvailable,
  catalogueSelection,
  activityTitle,
} from '../activity-entry';
import { ACTIVITY_CATALOGUE } from '../activity-catalogue';

function config(
  features: Partial<AppConfig['features']> = {},
  capabilities?: AppConfig['capabilities']
): AppConfig {
  return {
    ...(capabilities ? { capabilities } : {}),
    api_version: 'test',
    sse: { heartbeat_interval_seconds: 30 },
    rate_limits: { enabled: true, per_minute: 60, burst: 5 },
    i18n: { supported_languages: ['en'], default_language: 'en' },
    features: {
      tool_approval_enabled: true,
      attachments_enabled: false,
      rag_spaces_enabled: false,
      rag_spaces_embedding_model: 'test',
      journals_enabled: false,
      ...features,
    },
  };
}
const POLICY = {
  native: new Set<never>(),
  commands: new Set<string>(),
  radio: false,
  config: null,
};

it('keeps the chosen resident and venue when entering a private language conversation', () => {
  expect(
    activityEntry(
      { kind: 'workspace', id: 'language', venue: 'cafe', npc: 'keeper.cafe' },
      key => key
    )
  ).toEqual({ selection: 'world-language', venue: 'cafe', npc: 'keeper.cafe' });
});

it.each([
  ['en', en, 'Generate the image ', 'Call '],
  ['fr', fr, "Génère l'image ", 'Appelle '],
  ['de', de, 'Erzeuge das Bild ', 'Rufe '],
  ['es', es, 'Genera la imagen ', 'Llama a '],
  ['it', itLocale, "Genera l'immagine ", 'Chiama '],
  ['zh', zh, '生成图片 ', '拨打 '],
] as const)(
  'preserves explicit unsent prefixes, including the final space, in %s',
  (_, locale, image, call) => {
    const t = (key: string) => {
      if (key === 'world.activities.image_draft') return locale.world.activities.image_draft;
      if (key === 'world.activities.call_draft') return locale.world.activities.call_draft;
      return key;
    };
    expect(activityEntry({ kind: 'compose', id: 'image' }, t)).toEqual({
      selection: 'lia',
      draft: image,
    });
    expect(activityEntry({ kind: 'compose', id: 'call' }, t)).toEqual({
      selection: 'lia',
      draft: call,
    });
  }
);
it('keeps the requested gallery family as explicit host input and rejects unavailable bookmarks', () => {
  const policy = {
    native: new Set(['generated-assets'] as const),
    commands: new Set<string>(),
    radio: false,
    config: config(),
  };
  for (const tab of ['images', 'documents', 'screenshots', 'bookmarks'] as const)
    expect(activityEntry({ kind: 'gallery', tab }, key => key)).toEqual({
      selection: 'generated-assets',
      tab,
    });
  expect(activityAvailable({ kind: 'gallery', tab: 'bookmarks' }, policy)).toBe(false);
  expect(
    activityAvailable(
      { kind: 'gallery', tab: 'bookmarks' },
      { ...policy, config: config({ bookmarks_enabled: true }) }
    )
  ).toBe(true);
  expect(
    activityAvailable({ kind: 'gallery', tab: 'images' }, { ...policy, native: new Set() })
  ).toBe(false);
});
it.each(['station', 'cafe', 'teahouse'] as const)(
  'names the %s storefront and opens its own private preparation',
  venue => {
    const counter = { kind: 'workspace', id: 'language', venue } as const;
    const translate = (key: string) =>
      key === 'languageQuarter.venues.' + venue ? fr.languageQuarter.venues[venue] : key;
    expect(activityTitle(counter, translate)).toBe(fr.languageQuarter.venues[venue]);
    expect(activityEntry(counter, translate)).toEqual({ selection: 'world-language', venue });
  }
);
it('does not mount gated workspaces until the instance confirms the same native feature', () => {
  for (const id of ['meetings', 'workboard', 'sms', 'theatre', 'language', 'spaces'] as const) {
    expect(workspaceAvailable(id, null)).toBe(false);
    expect(workspaceAvailable(id, config())).toBe(false);
  }
  const enabled = config({
    meetings_enabled: true,
    workboard_enabled: true,
    sms_enabled: true,
    theatre_enabled: true,
    language_quarter_enabled: true,
    rag_spaces_enabled: true,
  });
  for (const id of [
    'meetings',
    'workboard',
    'sms',
    'theatre',
    'language',
    'spaces',
    'relations',
    'alerts',
    'registers',
  ] as const)
    expect(workspaceAvailable(id, enabled)).toBe(true);
});

it('opens the knowledge spaces as the library’s workspace, titled by their page', () => {
  // They left the settings (owner request 2026-12-18): the library opens their
  // screen, as the desk opens the workboard, never a settings section.
  const t = (key: string) => key;
  expect(ACTIVITY_CATALOGUE.knowledge).toEqual({ kind: 'workspace', id: 'spaces' });
  expect(activityEntry(ACTIVITY_CATALOGUE.knowledge, t)).toEqual({ selection: 'world-spaces' });
  expect(activityTitle(ACTIVITY_CATALOGUE.knowledge, t)).toBe('spaces.title');
  const off = config(
    { rag_spaces_enabled: true },
    { rag_spaces: { enabled: false, family: 'work' } }
  );
  expect(activityAvailable(ACTIVITY_CATALOGUE.knowledge, { ...POLICY, config: off })).toBe(false);
});

it('closes a workspace the operator switched off, whatever the deployment ceiling says', () => {
  // The ceiling mounts the routes; the operator's switch closes them (ADR-280).
  // A workspace still offered would open on a refusal.
  const ceiling = {
    meetings_enabled: true,
    workboard_enabled: true,
    sms_enabled: true,
    theatre_enabled: true,
    language_quarter_enabled: true,
  };
  for (const id of ['meetings', 'workboard', 'sms', 'theatre', 'language'] as const) {
    const capability = id === 'language' ? 'language_quarter' : id;
    const off = config(ceiling, { [capability]: { enabled: false, family: 'work' } });
    const on = config(ceiling, { [capability]: { enabled: true, family: 'work' } });
    expect(workspaceAvailable(id, off)).toBe(false);
    expect(activityAvailable({ kind: 'workspace', id }, { ...POLICY, config: off })).toBe(false);
    expect(workspaceAvailable(id, on)).toBe(true);
    // A map that does not carry the capability (an older API): the ceiling decides.
    expect(workspaceAvailable(id, config(ceiling, {}))).toBe(true);
    expect(workspaceAvailable(id, config({}, {}))).toBe(false);
  }
});

it('opens full activity workspaces from discovery while preserving native configuration in settings', () => {
  for (const token of ['meetings', 'sms'] as const) {
    expect(catalogueSelection(token, false)).toBe('world-' + token);
    expect(catalogueSelection(token, true)).toBe(token);
  }
  expect(catalogueSelection('memories', false)).toBe('memories');
});
it('routes every authored activity family into its real host with a readable title and an unsent draft', () => {
  const t = (key: string) => key;
  const expected = {
    'arcade-tic-tac-toe': 'world-arcade',
    appearance: 'world-avatar',
    health: 'health-metrics',
    assets: 'generated-assets',
    sms: 'world-sms',
    radio: 'world-radio',
    'generate-image': 'lia',
    weather: 'lia',
  } as const;
  for (const key of Object.keys(expected) as (keyof typeof expected)[]) {
    const activity = ACTIVITY_CATALOGUE[key];
    expect(activityEntry(activity, t).selection).toBe(expected[key]);
    expect(activityTitle(activity, t).length).toBeGreaterThan(0);
  }
  expect(activityEntry('lia', t)).toEqual({ selection: 'lia-menu' });
  expect(activityEntry(ACTIVITY_CATALOGUE.weather, t).draft).toBe('chat.slash.weather_intent');
  expect(activityEntry({ kind: 'command', id: 'unknown' }, t).draft).toBeUndefined();
  expect(activityTitle({ kind: 'command', id: 'unknown' }, t)).toBe('');
  expect(activityTitle({ kind: 'workspace', id: 'registers' }, t)).toBe('registers.title');
});
it('applies current instance and native permissions to each activity family without hiding public composition', () => {
  const policy = {
    native: new Set(['health-metrics'] as const),
    commands: new Set(['weather']),
    radio: false,
    config: null,
  };
  for (const key of ['appearance', 'health', 'generate-image', 'weather'] as const)
    expect(activityAvailable(ACTIVITY_CATALOGUE[key], policy)).toBe(true);
  // An unconfirmed instance (no configuration yet) never offers the arcade.
  expect(activityAvailable(ACTIVITY_CATALOGUE['arcade-tic-tac-toe'], policy)).toBe(false);
  expect(
    activityAvailable(ACTIVITY_CATALOGUE['arcade-tic-tac-toe'], {
      ...policy,
      config: config({ world_arcade_enabled: true }),
    })
  ).toBe(true);
  expect(activityAvailable('lia', policy)).toBe(true);
  expect(activityAvailable(ACTIVITY_CATALOGUE.sms, policy)).toBe(false);
  expect(activityAvailable(ACTIVITY_CATALOGUE.memories, policy)).toBe(false);
  expect(activityAvailable(ACTIVITY_CATALOGUE.news, policy)).toBe(false);
  expect(activityAvailable(ACTIVITY_CATALOGUE.radio, policy)).toBe(false);
  expect(activityAvailable(ACTIVITY_CATALOGUE.radio, { ...policy, radio: true })).toBe(true);
  expect(
    activityAvailable(ACTIVITY_CATALOGUE['arcade-tic-tac-toe'], {
      ...policy,
      config: config({ world_arcade_enabled: false }),
    })
  ).toBe(false);
});
