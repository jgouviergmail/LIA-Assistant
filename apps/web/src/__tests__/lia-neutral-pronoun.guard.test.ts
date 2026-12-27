// @vitest-environment node
/**
 * LIA is named, never « she ».
 *
 * LIA is an assistant: a text names LIA or turns the sentence, English says « it » and Chinese
 * « 它 » (owner's rule, 2026-12-20). The locales, the guides and the maps were cleaned that day.
 * Three days later the public pages carried the pronoun again — measured 2026-12-23: 171 English
 * and 208 Chinese sentences with a feminine pronoun, 160 of the English ones about LIA — and the
 * signed-in screens had never been read (21 English and 19 Chinese values more). It comes back
 * one key at a time, as the translation of a French « elle », and key parity cannot see it.
 *
 * English and Chinese are the two languages where the pronoun ALONE is the defect: neither gives
 * a gender to a noun, so « she » can only be a person. That is checkable without grammar: every
 * « she / her / hers / herself » and every « 她 » must sit inside a clause listed in PEOPLE
 * (Marie, Sarah, a contact's card). French, German, Spanish and Italian share their pronouns
 * with every feminine noun (« la réponse… elle »): they are read, not guarded.
 *
 * Release notes (`faq.changelog.*`) are history and stay as they were written.
 *
 * PEOPLE is not a debt list: it names the sentences that really are about a person. An entry
 * whose clause is gone, or covers no pronoun any more, fails too — left in place it would
 * quietly excuse the next « she » written at that key.
 */

import fs from 'fs';
import path from 'path';

import { describe, it, expect } from 'vitest';

import enLocale from '../../locales/en/translation.json';
import zhLocale from '../../locales/zh/translation.json';

type Lang = 'en' | 'zh';

const LANGS: readonly Lang[] = ['en', 'zh'];
const LOCALES: Record<Lang, unknown> = { en: enLocale, zh: zhLocale };
const PRONOUN: Record<Lang, RegExp> = { en: /\b(?:she|her|hers|herself)\b/gi, zh: /她/g };

const DATA_DIR = path.join(process.cwd(), 'src', 'data');
const GUIDES = ['how', 'why', 'story'] as const;
const MAPS = ['functional', 'history', 'technical'] as const;

/** Release notes are history. */
const HISTORY_PREFIX = 'faq.changelog.';
/** A map text carries, beside each translation, the fingerprint of its French source. */
const FINGERPRINT_KEY = 'src';

/** One text of the app: where it lives, and its words. */
interface Text {
  readonly where: string;
  readonly value: string;
}

/** A clause that is about a person: the store and key it sits at, and its exact words. */
interface Person {
  readonly where: string;
  readonly text: string;
}

interface Occurrence {
  readonly where: string;
  readonly index: number;
  readonly word: string;
  readonly around: string;
}

/**
 * Sentences about a person, by language. `where` is the store and the key
 * (`locale:`, `guide:`, `map:<file>:`, `user-guide:`); `text` is the clause, word for word.
 * Named people (Marie, Sarah, Emma, Claire, Ana, Lea), Marie Curie, a narrator's voice, a
 * resident of the language quarter, and « she » quoted as an example of a memory.
 */
const PEOPLE: Record<Lang, readonly Person[]> = {
  en: [
    { where: 'locale:languageQuarter.residents.dog_walker', text: 'out walking her dog' },
    {
      where: 'locale:settings.admin.voiceLibrary.design.instructionPlaceholder',
      text: 'calm narrator in her forties',
    },
    {
      where: 'locale:settings.admin.voiceLibrary.design.instructionPlaceholder',
      text: 'slight smile in her voice',
    },
    {
      where: 'locale:faq.sections.getting_started.questions.q4.answer',
      text: 'Marie Curie when she won her Nobel',
    },
    { where: 'locale:faq.sections.chat.questions.q19.answer', text: 'her contact card' },
    { where: 'locale:faq.sections.chat.questions.q19.answer', text: 'LIA remembers about her' },
    { where: 'locale:faq.sections.settings.questions.q9.answer', text: 'She likes black coffee' },
    { where: 'locale:faq.sections.settings.questions.q9.answer', text: 'She exercises on Tuesday' },
    {
      where: 'locale:faq.sections.telephony.questions.q1.answer',
      text: "and ask if she's free Tuesday evening",
    },
    { where: 'locale:faq.sections.peers.questions.q3.answer', text: 'Marie chose as her default' },
    { where: 'locale:faq.sections.relations.questions.q9.answer', text: 'do I owe her' },
    { where: 'locale:faq.sections.relations.questions.q9.answer', text: 'phone her and ask' },
    {
      where: 'locale:faq.sections.tool_examples_external.questions.q9.answer',
      text: 'Marie Curie when she got her Nobel',
    },
    { where: 'locale:landing.chapters.c6.s_confirm', text: 'will hand to her assistant' },
    { where: 'locale:landing.chapters.c6.s_delivered', text: 'her assistant passed it' },
    {
      where: 'locale:landing.day.family.s2_text',
      text: 'shared availability against hers and prepares a',
    },
    { where: 'locale:landing.day.family.s2_text', text: 'You choose what her assistant receives' },
    {
      where: 'locale:landing.catalog_explorer.feature_examples.peer_images.result',
      text: 'copy goes to her gallery and her',
    },
    {
      where: 'locale:landing.catalog_explorer.feature_examples.tools_contacts.request',
      text: 'card before calling her',
    },
    {
      where: 'locale:landing.catalog_explorer.feature_examples.tools_contacts.result',
      text: 'Her numbers',
    },
    {
      where: 'locale:landing.catalog_explorer.feature_examples.tools_contacts.result',
      text: 'her latest mail and',
    },
    {
      where: 'locale:landing.home.day.moments.work_claire.answer',
      text: 'quote you promised her on Thursday',
    },
    {
      where: 'locale:landing.home.day.moments.work_claire.answer',
      text: 'and her contract to review',
    },
    { where: 'locale:landing.home.day.moments.work_report.ask', text: 'Send her the notes from' },
    { where: 'locale:showroom.request', text: 'what I promised her' },
    {
      where: 'locale:showroom.m.overloaded_morning.response.intro',
      text: 'Emma waiting on her reply',
    },
    { where: 'locale:showroom.m.memory_dinner.tagline', text: 'Sarah shares her availability' },
    {
      where: 'locale:showroom.m.memory_dinner.request',
      text: 'Check the availability she shares with me',
    },
    {
      where: 'locale:showroom.m.memory_dinner.request',
      text: 'consider her preferences and draft',
    },
    { where: 'locale:showroom.m.memory_dinner.facts.last_dinner', text: 'she loved it' },
    { where: 'locale:showroom.m.memory_dinner.response.intro', text: "she's vegetarian" },
    { where: 'locale:showroom.personal.memory_dinner.fact_4', text: 'her contact address is' },
    { where: 'user-guide:chapters.people.scene.work[0]', text: 'Her card' },
    { where: 'user-guide:chapters.people.scene.card[2]', text: 'You owe her' },
    {
      where: 'user-guide:chapters.together.cases[0].then',
      text: "Lea's assistant gives her your message",
    },
    { where: 'user-guide:chapters.together.cases[0].then', text: 'name and in her language' },
    {
      where: 'user-guide:chapters.together.cases[1].then',
      text: 'If Lea shares her availability with you',
    },
  ],
  zh: [
    { where: 'locale:faq.sections.chat.questions.q19.answer', text: '她的联系人卡片' },
    { where: 'locale:faq.sections.chat.questions.q19.answer', text: '对她的了解' },
    { where: 'locale:faq.sections.settings.questions.q9.answer', text: '她喜欢黑咖啡' },
    { where: 'locale:faq.sections.settings.questions.q9.answer', text: '她周二晚上运动' },
    { where: 'locale:faq.sections.telephony.questions.q1.answer', text: '问她周二晚上是否有空' },
    { where: 'locale:faq.sections.relations.questions.q9.answer', text: '我欠她什么' },
    { where: 'locale:landing.chapters.c6.s_confirm', text: '我将把这段话交给她的助手' },
    { where: 'locale:landing.chapters.c6.s_delivered', text: '她的助手已转告并确' },
    { where: 'locale:landing.day.family.s2_text', text: '共享的空闲时间和她的空闲时间对照起' },
    { where: 'locale:landing.day.family.s2_text', text: '她的助手收到什么' },
    {
      where: 'locale:landing.catalog_explorer.feature_examples.peer_images.result',
      text: '一份副本进入她的图库和聊天',
    },
    {
      where: 'locale:landing.catalog_explorer.feature_examples.tools_contacts.result',
      text: '她的号码',
    },
    { where: 'locale:landing.home.day.moments.work_claire.answer', text: '你周四答应她的报价' },
    { where: 'locale:landing.home.day.moments.work_claire.answer', text: '以及她待审阅的合同' },
    { where: 'locale:landing.home.day.moments.work_report.ask', text: '们会议的纪要发给她' },
    { where: 'locale:showroom.request', text: '找出我对她的承诺' },
    { where: 'locale:showroom.m.memory_dinner.request', text: '查看她向我分享的空闲时' },
    { where: 'locale:showroom.m.memory_dinner.request', text: '考虑她的偏好并起草邀请' },
    { where: 'locale:showroom.m.memory_dinner.facts.last_dinner', text: '她非常喜欢' },
    { where: 'locale:showroom.m.memory_dinner.response.intro', text: '她是素食者' },
    { where: 'locale:showroom.personal.memory_dinner.fact_4', text: '她的联系地址可用' },
    { where: 'user-guide:chapters.people.scene.work[0]', text: '她的卡片' },
    { where: 'user-guide:chapters.people.scene.card[2]', text: '你欠她' },
  ],
};

function flatten(node: unknown, at: string, out: Text[]): Text[] {
  if (typeof node === 'string') {
    out.push({ where: at, value: node });
  } else if (Array.isArray(node)) {
    node.forEach((item, index) => flatten(item, `${at}[${index}]`, out));
  } else if (node && typeof node === 'object') {
    for (const [key, item] of Object.entries(node)) {
      flatten(item, at ? `${at}.${key}` : key, out);
    }
  }
  return out;
}

const under = (store: string, texts: readonly Text[]): Text[] =>
  texts.map(text => ({ where: `${store}${text.where}`, value: text.value }));

const readJson = (...segments: string[]): unknown =>
  JSON.parse(fs.readFileSync(path.join(DATA_DIR, ...segments), 'utf-8'));

/** The four stores a reader meets: the locale, the guides, the living maps, the user guide. */
function storesOf(lang: Lang): Record<string, Text[]> {
  return {
    locale: under(
      'locale:',
      flatten(LOCALES[lang], '', []).filter(text => !text.where.startsWith(HISTORY_PREFIX))
    ),
    guides: GUIDES.map(name => ({
      where: `guide:${name}`,
      value: fs.readFileSync(path.join(DATA_DIR, 'guides', `${name}.${lang}.md`), 'utf-8'),
    })),
    maps: MAPS.flatMap(name =>
      under(
        `map:${name}:`,
        flatten(readJson('maps', 'text', `${name}.${lang}.json`), '', []).filter(
          text => !text.where.endsWith(FINGERPRINT_KEY)
        )
      )
    ),
    userGuide: under(
      'user-guide:',
      flatten(readJson('user-guide', 'text', `${lang}.json`), '', [])
    ),
  };
}

/** Every stretch of `value` that one of the clauses covers. */
function coveredBy(value: string, clauses: readonly string[]): [number, number][] {
  const spans: [number, number][] = [];
  for (const clause of clauses) {
    for (let at = value.indexOf(clause); at !== -1; at = value.indexOf(clause, at + 1)) {
      spans.push([at, at + clause.length]);
    }
  }
  return spans;
}

/** The feminine pronouns of `value` that no clause covers, as [index, word]. */
function uncovered(value: string, lang: Lang, clauses: readonly string[]): [number, string][] {
  const spans = coveredBy(value, clauses);
  return [...value.matchAll(PRONOUN[lang])]
    .map(hit => [hit.index, hit[0]] as [number, string])
    .filter(([at, word]) => !spans.some(([from, to]) => from <= at && at + word.length <= to));
}

/** Every feminine pronoun that sits outside the clauses listed for its own text. */
function genderedOutsidePeople(
  texts: readonly Text[],
  lang: Lang,
  people: readonly Person[]
): Occurrence[] {
  return texts.flatMap(({ where, value }) => {
    const clauses = people.filter(person => person.where === where).map(person => person.text);
    return uncovered(value, lang, clauses).map(([index, word]) => ({
      where,
      index,
      word,
      around: value.slice(Math.max(0, index - 50), index + word.length + 50),
    }));
  });
}

/** The entries that excuse nothing: their text is gone, or their clause covers no pronoun. */
function stalePeople(texts: readonly Text[], lang: Lang, people: readonly Person[]): Person[] {
  const values = new Map(texts.map(text => [text.where, text.value]));
  return people.filter(person => {
    const value = values.get(person.where);
    if (value === undefined) return true;
    return uncovered(value, lang, []).length === uncovered(value, lang, [person.text]).length;
  });
}

describe('LIA is named, never « she » — the rule on small worlds', () => {
  const world = (value: string, where = 'locale:a.key'): Text[] => [{ where, value }];

  it('refuses an English feminine pronoun in each of its forms, whatever the case', () => {
    for (const sentence of [
      'LIA says so herself.',
      'She answers at once.',
      'Ask her tomorrow.',
      'The choice is hers.',
    ]) {
      expect(genderedOutsidePeople(world(sentence), 'en', []), sentence).toHaveLength(1);
    }
  });

  it('leaves « it » alone, and the words that merely hold the same letters', () => {
    const quiet =
      'LIA answers on its own; there, another shepherd gathers the others at Sheffield.';
    expect(genderedOutsidePeople(world(quiet), 'en', [])).toEqual([]);
  });

  it('refuses the Chinese feminine pronoun and leaves the neutral one', () => {
    expect(genderedOutsidePeople(world('她会回答。'), 'zh', [])).toHaveLength(1);
    expect(genderedOutsidePeople(world('它会回答，LIA 也会。'), 'zh', [])).toEqual([]);
  });

  it('excuses a pronoun inside a listed clause, and only that one', () => {
    const texts = world('Sarah shares her availability. LIA adds her own note.');
    const people: Person[] = [{ where: 'locale:a.key', text: 'Sarah shares her availability' }];

    const left = genderedOutsidePeople(texts, 'en', people);

    expect(left.map(found => found.index)).toEqual([texts[0].value.indexOf('her own')]);
  });

  it('never lets a clause listed for one text excuse the same words in another', () => {
    const texts = world('Sarah shares her availability.', 'locale:another.key');
    const people: Person[] = [{ where: 'locale:a.key', text: 'Sarah shares her availability' }];

    expect(genderedOutsidePeople(texts, 'en', people)).toHaveLength(1);
  });

  it('calls an entry stale once its text is gone, its clause is gone, or it covers no pronoun', () => {
    const texts = world('Sarah shares her availability with another person.');
    const live: Person = { where: 'locale:a.key', text: 'Sarah shares her availability' };
    const noSuchText: Person = { where: 'locale:removed.key', text: 'her' };
    const noSuchClause: Person = { where: 'locale:a.key', text: 'Marie shares her calendar' };
    const coversNothing: Person = { where: 'locale:a.key', text: 'another person' };

    expect(stalePeople(texts, 'en', [live, noSuchText, noSuchClause, coversNothing])).toEqual([
      noSuchText,
      noSuchClause,
      coversNothing,
    ]);
  });
});

describe.each(LANGS)('LIA is named, never « she » — the texts of the app (%s)', lang => {
  const stores = storesOf(lang);
  const texts = Object.values(stores).flat();

  it('reads the four stores, so that a moved file cannot turn the guard into a silence', () => {
    const sizes = Object.fromEntries(
      Object.entries(stores).map(([name, list]) => [name, list.length])
    );

    expect(sizes.locale).toBeGreaterThan(1000);
    expect(sizes.guides).toBe(GUIDES.length);
    expect(sizes.maps).toBeGreaterThan(100);
    expect(sizes.userGuide).toBeGreaterThan(10);
  });

  it('carries no feminine pronoun outside a sentence about a person', () => {
    const unexpected = genderedOutsidePeople(texts, lang, PEOPLE[lang]).map(
      found => `${found.where} — « ${found.word} » in: …${found.around}…`
    );

    expect(
      unexpected,
      'a feminine pronoun stands where LIA should be named. Name LIA or turn the sentence ' +
        '(English « it / its », Chinese « 它 »). If the sentence really is about a person, add ' +
        `its clause to PEOPLE, word for word:\n  ${unexpected.join('\n  ')}`
    ).toEqual([]);
  });

  it('keeps no entry in PEOPLE that excuses nothing', () => {
    const stale = stalePeople(texts, lang, PEOPLE[lang]).map(
      person => `${person.where} — « ${person.text} »`
    );

    expect(
      stale,
      'these entries of PEOPLE name a text or a clause that is gone, or a clause that no longer ' +
        `carries a pronoun — delete them:\n  ${stale.join('\n  ')}`
    ).toEqual([]);
  });
});
