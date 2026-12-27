/** How the guide's search reads what is typed, on chapters made up for each rule. */

import { describe, expect, it } from 'vitest';

import { guideChapter, type GuideChapterId } from '../chapters';
import type { GuideOffer } from '../offer';
import { resolveGuideText } from '../references';
import { guideSearchIndex, searchGuide, soughtRanges } from '../search';
import type { GuideSearchableChapter } from '../view';
import { labelsOf } from './catalogue';

const EVERYTHING: GuideOffer = { page: () => true, setting: () => true };

function chapter(
  id: GuideChapterId,
  title: string,
  said: Partial<Omit<GuideSearchableChapter, 'id' | 'group' | 'title'>> = {}
): GuideSearchableChapter {
  return {
    id,
    group: guideChapter(id).group,
    title,
    promise: '',
    cases: [],
    steps: [],
    settings: [],
    tips: [],
    pages: [],
    index: {},
    ...said,
  };
}

/** A search of these chapters, with a few words that say nothing. */
function searchOf(chapters: readonly GuideSearchableChapter[], offer = EVERYTHING) {
  const index = guideSearchIndex({ chapters, emptyWords: 'comment un de mon à' }, offer);
  return {
    find: (query: string) => searchGuide(index, query),
    ids: (query: string) => searchGuide(index, query)?.map(found => found.chapter.id) ?? null,
  };
}

/** What a page would mark of a text. */
function marks(text: string, sought: Parameters<typeof soughtRanges>[1]): readonly string[] {
  return soughtRanges(text, sought).map(({ start, end }) => text.slice(start, end));
}

describe('an answer', () => {
  const { find } = searchOf([
    chapter('trust', 'Protéger ton compte', {
      promise: 'Tes données restent à toi.',
      cases: [{ title: 'Suivre ton budget', say: 'Combien ai-je dépensé ?', then: ['Un total.'] }],
      steps: [{ title: 'Ajoute une passkey', text: ['Ouvre ', 'Sécurité.'] }],
      tips: [['Garde une archive ailleurs.']],
    }),
  ]);
  const answer = (query: string) => find(query)?.[0]?.answer;

  it('is the sentence that says it, with the rubric and the heading it stands under', () => {
    expect(answer('sécurité')).toEqual({
      rubric: 'steps',
      title: 'Ajoute une passkey',
      text: 'Ouvre Sécurité.',
      said: false,
    });
    expect(answer('archive')).toEqual({
      rubric: 'tips',
      title: null,
      text: 'Garde une archive ailleurs.',
      said: false,
    });
  });

  it('tells apart a sentence to say to LIA', () => {
    expect(answer('dépensé')).toMatchObject({ rubric: 'cases', said: true });
  });

  it('is left to the title and the promise when they say as much', () => {
    expect(find('compte')).toHaveLength(1);
    expect(answer('compte')).toBeNull();
    expect(answer('données')).toBeNull();
  });
});

describe('what is typed', () => {
  const { find, ids } = searchOf([
    chapter('planning', 'Organiser ton agenda', { tips: [['Tu peux annuler un rappel.']] }),
    chapter('create', 'Traduire un texte', { tips: [['Un moteur de recherche aide aussi.']] }),
    chapter('trust', 'Choisir un mot de passe'),
  ]);

  it('is found whatever its accents, its capitals and its order', () => {
    expect(ids('RAPPEL annuler')).toEqual(['planning']);
    expect(ids('Tèxte')).toEqual(['create']);
  });

  it('is found under another form, and begun', () => {
    expect(ids('traduis')).toEqual(['create']);
    expect(ids('rappels')).toEqual(['planning']);
    expect(ids('annu')).toEqual(['planning']);
  });

  it('is taken for itself when the guide has it: « mot » is not « moteur »', () => {
    expect(ids('mot')).toEqual(['trust']);
    const { ids: accounts } = searchOf([
      chapter('practice', 'Ton compteur de pas'),
      chapter('trust', 'Protéger ton compte'),
    ]);
    expect(accounts('compte')).toEqual(['trust']);
    expect(accounts('comptes')).toEqual(['trust']);
    expect(accounts('compt')).toEqual(['practice', 'trust']);
  });

  it('keeps what tells, and sets the rest aside', () => {
    expect(ids('comment annuler un rappel svp')).toEqual(['planning']);
    const [found] = find('comment annuler un rappel svp') ?? [];
    expect(marks('Tu peux annuler un rappel.', found.sought)).toEqual(['annuler', 'rappel']);
  });

  it('is nothing to look for yet, or found nowhere: two different things', () => {
    expect(['', '  ', 'a', 'comment', 'comment un'].map(ids)).toEqual(Array(5).fill(null));
    expect(ids('zut')).toEqual([]);
  });
});

describe('a name of the index', () => {
  const { find, ids } = searchOf([
    chapter('trust', 'Protéger ton compte', {
      cases: [{ title: 'Suivre ton budget', say: null, then: ['Le budget du mois.'] }],
      steps: [{ title: 'Ajoute une passkey', text: ['Plus rien à retenir.'] }],
      index: { budget: 'prix, tarif', passkey: 'mot de passe' },
    }),
    chapter('create', 'Écrire', { tips: [['Un mot à la fois.']] }),
  ]);

  it('leads to the sentence with the word the guide uses instead, and marks it there', () => {
    const [found] = find('prix') ?? [];
    expect(found.chapter.id).toBe('trust');
    expect(found.answer).toMatchObject({ title: 'Suivre ton budget', text: 'Le budget du mois.' });
    expect(marks('Le budget du mois.', found.sought)).toEqual(['budget']);
  });

  it('of several words counts once they are all typed', () => {
    expect(ids('mot de passe')?.[0]).toBe('trust');
    expect(ids('mot')).toEqual(['create']);
  });
});

describe('the name of a page or of a setting', () => {
  const PEOPLE = chapter('people', 'Suivre tes proches', {
    pages: [{ page: 'relations', label: 'Relations' }],
    tips: [['Un mot par semaine.']],
  });
  const TOGETHER = chapter('together', 'À plusieurs', { index: { inviter: 'relations' } });

  it('leads to the chapter that teaches it before the words of the index', () => {
    expect(searchOf([TOGETHER, PEOPLE]).ids('relations')).toEqual(['people', 'together']);
  });

  it('leads nowhere when the page is not offered', () => {
    const closed: GuideOffer = { page: page => page !== 'relations', setting: () => true };
    expect(searchOf([TOGETHER, PEOPLE], closed).ids('relations')).toEqual(['together']);
  });
});

describe('the order of the answers', () => {
  it('puts first the chapter that is about it', () => {
    const { ids } = searchOf([
      chapter('mail', 'Gérer ta boîte', { tips: [['Un rappel aide.']] }),
      chapter('planning', 'Poser un rappel'),
    ]);
    expect(ids('rappel')).toEqual(['planning']);
  });

  it('puts first the one that says it all in one sentence', () => {
    const { ids } = searchOf([
      chapter('mail', 'Gérer', { tips: [['Relie un compte.'], ['Google aussi.']] }),
      chapter('planning', 'Organiser', { tips: [['Relie ton compte Google.']] }),
    ]);
    expect(ids('compte google')).toEqual(['planning', 'mail']);
  });

  it('puts a setting found by its keywords after a sentence that says the word', () => {
    const setting = {
      token: 'voice-mode' as const,
      title: 'Mode vocal',
      path: '',
      why: 'La voix de LIA.',
      required: false,
      keywords: 'micro oral',
    };
    const { find } = searchOf([
      chapter('voice', 'Parler', { settings: [setting], tips: [['Touche le micro.']] }),
      chapter('look', 'Choisir', { settings: [{ ...setting, keywords: 'police' }] }),
    ]);
    expect(find('micro')?.map(({ answer }) => answer?.rubric)).toEqual(['tips']);
    expect(find('police')?.map(({ answer }) => answer?.title)).toEqual(['Mode vocal']);
  });
});

describe('what the instance does not offer', () => {
  const chapters = [
    chapter('chat', 'Discuter', {
      steps: [
        { title: 'Note', text: resolveGuideText('Ouvre [[page:workboard]] ici.', labelsOf('fr')) },
      ],
    }),
    chapter('workboard', 'Mener un projet'),
  ];

  it('is not found', () => {
    const closed: GuideOffer = { page: page => page !== 'workboard', setting: () => false };
    expect(searchOf(chapters).ids('note')).toEqual(['chat']);
    expect(searchOf(chapters, closed).ids('note')).toEqual([]);
    expect(searchOf(chapters).ids('projet')).toEqual(['workboard']);
    expect(searchOf(chapters, closed).ids('projet')).toEqual([]);
  });
});

describe('Chinese', () => {
  const { find, ids } = searchOf([
    chapter('mail', '处理你的邮件', { tips: [['没有你的同意，任何邮件都不会发出。']] }),
    chapter('planning', '安排你的日历'),
  ]);

  it('is read wherever the characters stand', () => {
    expect(ids('回复邮件')).toEqual(['mail']);
    expect(ids('日')).toEqual(['planning']);
  });

  it('marks the characters sought, never the whole sentence', () => {
    const [found] = find('邮件') ?? [];
    expect(marks('处理你的邮件', found.sought)).toEqual(['邮件']);
  });
});

describe('the marks', () => {
  it('fall on the characters as they are written, once each', () => {
    const { find } = searchOf([chapter('meetings', 'Résumer une RÉUNION', { index: {} })]);
    const [found] = find('reunion') ?? [];
    expect(marks('Résumer une RÉUNION, puis la réunion', found.sought)).toEqual([
      'RÉUNION',
      'réunion',
    ]);
  });

  it('join when they touch', () => {
    const sought = ['邮件', '件箱'].map(word => ({ word, reach: 'itself' as const }));
    expect(marks('打开邮件箱', sought)).toEqual(['邮件箱']);
  });
});
