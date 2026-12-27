/** The rules that turn the guide's files into its pages, and keep its translations honest. */

import { describe, expect, it } from 'vitest';

import type { SettingsSectionToken } from '@/lib/settings-sections';

import {
  guideParts,
  partsBehind,
  stampsAfter,
  withStamps,
} from '../../../../scripts/user-guide-parts.mjs';
import type { GuidePage } from '../chapters';
import { chapterIsOffered, textIsOffered, type GuideOffer } from '../offer';
import { guidePlainText, resolveGuideText } from '../references';
import { typeset } from '../typography';
import { labelsOf } from './catalogue';

const t = labelsOf('fr');

/** An instance where everything is offered but what is named here. */
function offerWithout(closed: {
  pages?: readonly GuidePage[];
  settings?: readonly SettingsSectionToken[];
}): GuideOffer {
  return {
    page: page => !closed.pages?.includes(page),
    setting: token => !closed.settings?.includes(token),
  };
}

describe('a sentence of the guide', () => {
  it('names a page, a setting and a button as the application does today', () => {
    expect(
      resolveGuideText(
        'Ouvre [[page:home]], puis [[setting:feed]] et [[label:chat.hitl.actions.confirm]].',
        t
      )
    ).toEqual([
      'Ouvre ',
      { kind: 'page', page: '', label: t('navigation.dashboard') },
      ', puis ',
      { kind: 'setting', setting: 'feed', label: expect.any(String) },
      ' et ',
      { kind: 'label', label: t('chat.hitl.actions.confirm') },
      '.',
    ]);
  });

  it.each(['[[page:nowhere]]', '[[setting:nothing]]', '[[label:no.such.key]]', '[[button:chat]]'])(
    'refuses %s, which names nothing',
    reference => {
      expect(() => resolveGuideText(`Ouvre ${reference}.`, t)).toThrow(/names nothing/);
    }
  );

  it('reads as plain words where links have no place', () => {
    const text = resolveGuideText('Ouvre [[page:chat]] maintenant', t);
    expect(guidePlainText(text)).toBe(`Ouvre ${t('navigation.chat')} maintenant`);
  });

  it('keeps French signs with their word, and leaves other languages alone', () => {
    expect(typeset('fr', 'Prêt ? Dis « oui » : LIA part !')).toBe(
      'Prêt\u00a0? Dis «\u00a0oui\u00a0»\u00a0: LIA part\u00a0!'
    );
    expect(typeset('en', 'Ready ? « yes »')).toBe('Ready ? « yes »');
  });

  it('never cuts an hour or a temperature in two, in any language', () => {
    expect(typeset('fr', 'Pars à 13 h 30, à 30 minutes')).toBe(
      'Pars à 13\u00a0h\u00a030, à 30 minutes'
    );
    expect(typeset('fr', 'Les 3 heures')).toBe('Les 3 heures');
    expect(typeset('de', 'Fahr um 13:30 Uhr los')).toBe('Fahr um 13:30\u00a0Uhr los');
    expect(typeset('en', 'Rain at 5 pm, 14 °C')).toBe('Rain at 5\u00a0pm, 14\u00a0°C');
  });
});

describe('what an instance does not offer', () => {
  const text = resolveGuideText('Ouvre [[page:spaces]] ou [[setting:connectors]].', t);

  it('takes with it the sentences that name it', () => {
    expect(textIsOffered(text, offerWithout({}))).toBe(true);
    expect(textIsOffered(text, offerWithout({ pages: ['spaces'] }))).toBe(false);
    expect(textIsOffered(text, offerWithout({ settings: ['connectors'] }))).toBe(false);
  });

  it('takes a chapter only when nothing is left to open', () => {
    // The workboard is one page; meetings keep their settings when their page is closed.
    expect(chapterIsOffered('workboard', offerWithout({ pages: ['workboard'] }))).toBe(false);
    expect(chapterIsOffered('meetings', offerWithout({ pages: ['meetings'] }))).toBe(true);
  });
});

describe('a translation and its French', () => {
  const french = {
    welcome: { scene: { ask: ['Bonjour'] } },
    first_steps: { hello: { title: 'Dis bonjour' } },
    pages: { chat: 'La discussion' },
    chapters: { mail: { title: 'Tes mails' }, voice: { title: 'Ta voix' } },
  };
  const parts = Object.keys(guideParts(french));
  const recorded = { src: stampsAfter(french, {}, parts) };

  it('is up to date once every part is recorded', () => {
    expect(partsBehind(french, recorded)).toEqual([]);
    expect(partsBehind(french, {})).toEqual(parts);
  });

  it('falls behind on the one part whose French changed', () => {
    const edited = { ...french, chapters: { ...french.chapters, mail: { title: 'Ta boîte' } } };
    expect(partsBehind(edited, recorded)).toEqual(['mail']);
    // Recording another part does not hide it.
    expect(partsBehind(edited, { src: stampsAfter(edited, recorded, ['voice']) })).toEqual([
      'mail',
    ]);
    expect(partsBehind(edited, { src: stampsAfter(edited, recorded, ['mail']) })).toEqual([]);
  });

  it('forgets the stamp of a chapter that is gone', () => {
    const shorter = { ...french, chapters: { voice: french.chapters.voice } };
    expect(Object.keys(stampsAfter(shorter, recorded, []))).toEqual([
      'welcome',
      'first_steps',
      'pages',
      'voice',
    ]);
  });

  it.each(['\n', '\r\n'])('is stamped without touching its words (line ending %j)', eol => {
    const words = ['  "welcome": { "scene": {} }', '}', ''].join(eol);
    const before = ['{', '  "src": {', '    "old": "0"', '  },', words].join(eol);
    const after = withStamps(before, { welcome: 'abc', mail: 'def' });
    expect(after).toBe(
      ['{', '  "src": {', '    "welcome": "abc",', '    "mail": "def"', '  },', words].join(eol)
    );
    // The empty stamps a new language starts with.
    expect(withStamps(`{${eol}  "src": {},${eol}${words}`, { welcome: 'abc' })).toContain(words);
  });

  it('refuses a file that holds no stamps', () => {
    expect(() => withStamps('{ "welcome": {} }', {})).toThrow(/"src"/);
  });
});
