/**
 * What the server sends is read through the door; every other check says why it is local.
 *
 * A request can succeed and its answer still be unreadable here. The door
 * (`readAnswer`, `tryReadAnswer`, `tryReadPart`, `decode` on the read hook, and
 * `useAnswerPart` where a component draws) says that refusal twice: to the caller, as
 * a typed failure or a null, and to the server, which only saw a 2xx. An answer
 * validated on the spot says it to nobody: measured 2026-12-08, the discussions
 * settings stayed unreadable for ten days behind a `safeParse` in a component, and a
 * census found 90 checks outside the door, none of them said.
 *
 * Declared, never inferred: every module that validates on the spot is declared here
 * with how many checks it holds and why each kind is local. A new check in any module,
 * declared or not, is refused until it goes through the door or says why it cannot.
 * Two shapes are answers whatever a module declares, and stay refused:
 * `schema.parse(await …)` and `schema.safeParse(….data)`.
 */
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

/** Why a check stays on the spot. */
type LocalKind =
  /** A value the browser itself produced: an address, a field, a stored value, a projection. */
  | 'browser'
  /** One shape tried among others (an error's body matched against the refusals a page can
   *  name): a mismatch is another case, never a refusal of an answer. */
  | 'shape-tried'
  /** A part drawn by a reader several surfaces share, which cannot name the request it came
   *  with: its closed forms are held equal to the server's by the two shape guards (ADR-411),
   *  and a part it cannot read draws nothing. */
  | 'drawn'
  /** Content of the web origin or the operator's media host, read anonymously: no API answer. */
  | 'web-origin'
  /** The Next server reading the API for the person: its own failure answers the browser. */
  | 'next-server'
  /** A protocol that says its own refusal in place: World's frames and fenced reads, the
   *  debug stream's gaps. */
  | 'protocol';

interface Local {
  sites: Partial<Record<LocalKind, number>>;
  reason: string;
}

/** Every module that validates on the spot, by its path under `src`. */
const LOCAL_CHECKS: Readonly<Record<string, Local>> = {
  'app/api/rag-upload/[spaceId]/route.ts': {
    sites: { 'next-server': 2 },
    reason:
      'The Next server reads, for the person, the command status the page reads at the door ' +
      '(useApplicationCommandStatus), which says a drift; its own refusal answers the browser ' +
      'as a failed upload.',
  },
  'components/dashboard/DashboardNavigation.tsx': {
    sites: { browser: 1 },
    reason: "An identifier the page's own address carries, checked before it opens anything.",
  },
  'components/debug/archive.ts': {
    sites: { browser: 2 },
    reason:
      'Observations this browser stored in its session, read back after a reload: an entry ' +
      'that no longer reads is dropped from its own archive.',
  },
  'components/debug/legacy.ts': {
    sites: { browser: 1 },
    reason:
      'Entries this browser stored under the former session key, migrated once: an entry ' +
      'that no longer reads is dropped.',
  },
  'components/debug/transport.ts': {
    sites: { protocol: 4 },
    reason:
      'The debug stream counts a frame it cannot read as a gap the admin panel shows, and a ' +
      'lease renewal that does not answer « active » ends the observation in the panel.',
  },
  'features/world/WorldAvatarFields.tsx': {
    sites: { browser: 2 },
    reason: "The person's own field values, checked before a change is offered.",
  },
  'features/world/WorldSeasonControls.tsx': {
    sites: { browser: 2 },
    reason: "A list's chosen value, checked against the closed set the control offers.",
  },
  'features/world/message-input.ts': {
    sites: { browser: 1 },
    reason: 'The scope the page holds for a write, checked before a message is prepared.',
  },
  'features/world/message-protocol.ts': {
    sites: { browser: 2 },
    reason:
      'A recipient and a message identifier the page is about to send, checked before they ' +
      'leave (the mailbox read itself goes through the door).',
  },
  'features/world/photo-projection.ts': {
    sites: { browser: 1 },
    reason:
      'An appearance the page projects from a preference the door already read, or from its ' +
      'own default.',
  },
  'features/world/protocol.ts': {
    sites: { protocol: 2 },
    reason:
      "World's live frames: a frame of another version is the reload the world asks for " +
      '(WorldProtocolMismatch), one it cannot read closes the connection, both said in place.',
  },
  'hooks/useApplicationCommandStatus.ts': {
    sites: { browser: 1 },
    reason: 'The command identifier the card was given, checked before any read is made.',
  },
  'hooks/useHabitProposals.ts': {
    sites: { 'shape-tried': 2 },
    reason:
      "A decision's error body matched against the refusals the page names (a closed list " +
      'the closed-lists guard holds); any other failure keeps the generic sentence.',
  },
  'lib/application-recording-device.ts': {
    sites: { browser: 1 },
    reason: 'The device snapshot this browser registered itself.',
  },
  'lib/content-classification.ts': {
    sites: { drawn: 1 },
    reason:
      'A badge part the briefing cards, the relations and the tools carry alike: held equal ' +
      "to the server's by both shape guards, and one it cannot read draws no badge.",
  },
  'lib/feed/kept.ts': {
    sites: { browser: 1 },
    reason:
      'The feed this browser kept from its last read (ADR-422 amendment 2026-12-19), read back ' +
      'at the next visit: an entry an earlier build wrote in another shape is dropped, and the ' +
      'read the page sends at the door shows the feed.',
  },
  'lib/landing/beats-schema.ts': {
    sites: { 'web-origin': 1 },
    reason: "A video's beat map, served anonymously by the web origin's public route.",
  },
  'lib/landing/media-origin.ts': {
    sites: { 'web-origin': 1 },
    reason: "The operator's media manifest, read anonymously from the media host.",
  },
  'lib/landing/media.ts': {
    sites: { 'web-origin': 2 },
    reason: "The operator's media manifest, read anonymously from the media host.",
  },
  'lib/mail-reply-state.ts': {
    sites: { drawn: 1 },
    reason:
      'The reply state every surface listing mail carries (ADR-379): held equal to the ' +
      "server's by the closed-lists guard; one it cannot read is « not known », never « unanswered ».",
  },
  'lib/mcp-oauth-callback.ts': {
    sites: { browser: 1 },
    reason: "A command identifier the provider's return address carries, checked before any read.",
  },
  'lib/skill-keys.ts': {
    sites: { 'shape-tried': 1 },
    reason: "A key act's error body matched against the refusals the key form names.",
  },
  'lib/sms/read-error.ts': {
    sites: { 'shape-tried': 1 },
    reason: "A read's error body matched against the refusals the SMS screens name.",
  },
  'lib/sms/sending.ts': {
    sites: { 'shape-tried': 2 },
    reason:
      "A send's error body matched against the coded and the field refusals, each with its " +
      'sentence; any other failure keeps the generic one.',
  },
  'lib/workbench/card-target.ts': {
    sites: { drawn: 1 },
    reason:
      "A card's kind attribute, a presentation hint read while the answer is drawn: held " +
      "equal to the server's by the closed-lists guard; an unknown kind opens no tool.",
  },
};

/** A request's answer validated where it returns. */
const INLINE_RESULT = /\.parse\(\s*await\b/g;
/** A read's data validated by whoever shows it; an error's body is no answer. */
const INLINE_DATA = /\.safeParse\(\s*(?!error\.)(?:[A-Za-z_$][\w$]*\.)*data\s*\)/g;
/** A validation: a schema's `parse`/`safeParse`, or a read that says nothing. */
const CHECK = /\.\s*(?:safeParse|parse)(?:Async)?\(|\bpeek(?:Answer|Items)\(/g;
/** What precedes a `.parse(` that is no schema's. */
const NOT_A_SCHEMA = new Set([
  'JSON',
  'Date',
  'Number',
  'BigInt',
  'path',
  'url',
  'URL',
  'Intl',
  'DOMParser',
]);
/** The door, and the one reader allowed to read without saying (it says it after). */
const THE_DOOR = new Set(['lib/server-answer.ts', 'hooks/useAnswerPart.ts']);

const SOURCES = readSources(file => !file.isTest && /\.(ts|tsx)$/.test(file.relative));

function blanked(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\/|\/\/[^\n]*/g, comment => comment.replace(/[^\n]/g, ' '));
}

/** How many validations each module holds outside the door. */
function localChecks(files: readonly { relative: string; text: string }[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const file of files) {
    if (THE_DOOR.has(file.relative)) continue;
    const text = blanked(file.text);
    for (const match of text.matchAll(CHECK)) {
      const before = /([A-Za-z_$][\w$]*)\s*$/.exec(text.slice(0, match.index));
      if (match[0].includes('parse') && before && NOT_A_SCHEMA.has(before[1])) continue;
      counts.set(file.relative, (counts.get(file.relative) ?? 0) + 1);
    }
  }
  return counts;
}

/** Every place a module validates an answer on the spot. */
function inlineAnswers(files: readonly { relative: string; text: string }[]): string[] {
  return files.flatMap(file =>
    [INLINE_RESULT, INLINE_DATA].flatMap(shape =>
      [...file.text.matchAll(shape)].map(
        match => `${file.relative}:${file.text.slice(0, match.index).split('\n').length}`
      )
    )
  );
}

const total = (local: Local) => Object.values(local.sites).reduce((sum, n) => sum + (n ?? 0), 0);

describe('what the server sends is read through the door', () => {
  it('counts every validation, never JSON, a date or a comment (the guard sees what it guards)', () => {
    const fixture = [
      {
        relative: 'a.ts',
        text: [
          'const one = schema.parse(await mutate(endpoint, body));',
          'const two = z.object({ id: z.uuid() }).safeParse(value);',
          'const three = peekAnswer(schema, value);',
          'const four = await schema.safeParseAsync(value);',
          'const five = await schema.parseAsync(value);',
          'const six = peekItems(item, list);',
          '// const gone = schema.safeParse(value);',
          'const stamp = Date.parse(text);',
          'const raw = JSON.parse(text);',
          'const count = Number.parseInt(text, 10);',
          'const at = new URL(text);',
        ].join('\n'),
      },
      { relative: 'lib/server-answer.ts', text: 'const read = schema.safeParse(value);' },
    ];

    expect(localChecks(fixture)).toEqual(new Map([['a.ts', 6]]));
  });

  it('finds both answer shapes, across lines, and leaves an error body alone', () => {
    const fixture = [
      {
        relative: 'a.ts',
        text: [
          'const one = schema.parse(await mutate(endpoint, body));',
          'const two = schema.parse(',
          '  await apiClient.get(endpoint)',
          ');',
          'const three = schema.safeParse(query.data);',
          'const refusal = body.safeParse(error.data);',
        ].join('\n'),
      },
    ];

    expect(inlineAnswers(fixture)).toEqual(['a.ts:1', 'a.ts:2', 'a.ts:5']);
  });

  it('reads the tree: an empty walk would guard nothing', () => {
    expect(SOURCES.length).toBeGreaterThan(1500);
  });

  it('holds every check outside the door to its declaration', () => {
    const found = localChecks(SOURCES);
    const drifts = [...new Set([...found.keys(), ...Object.keys(LOCAL_CHECKS)])]
      .sort()
      .flatMap(module => {
        const counted = found.get(module) ?? 0;
        const declared = module in LOCAL_CHECKS ? total(LOCAL_CHECKS[module]) : 0;
        if (counted === declared) return [];
        return [`${module}: ${counted} check(s) on the spot, ${declared} declared`];
      });

    expect(
      drifts,
      'Read what the server sends through the door (lib/server-answer, useAnswerPart, or ' +
        '`decode` on the read hook), or declare the module here with the kind and reason of ' +
        'each local check.'
    ).toEqual([]);
  });

  it('keeps every answer shape at the door, whatever a module declares', () => {
    expect(inlineAnswers(SOURCES)).toEqual([]);
  });

  it('says why each local check is local', () => {
    expect(
      Object.entries(LOCAL_CHECKS)
        .filter(([, local]) => local.reason.trim().length < 40 || total(local) === 0)
        .map(([module]) => module)
    ).toEqual([]);
  });
});
