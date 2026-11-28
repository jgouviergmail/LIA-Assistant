import { describe, expect, it } from 'vitest';
import type { QuarterView } from '@/types/language';
import { languages } from '@/i18n/settings';
import { quarterVenues } from '../language-quarter';
import { QUARTER_FOLK, QUARTER_RESIDENTS } from '../quarter-folk';
import { practiceLanguageOf, quarterSpeechOf, talkLabel } from '../useQuarterSpeech';
import { encounterActivity } from '../activity-catalogue';

/** The server's cast for one language, as `GET /language/quarter` answers it. */
function cast(language: QuarterView['language']): QuarterView {
  return {
    language,
    venues: quarterVenues().map(venue => ({
      id: venue,
      sign: 'Sign ' + venue,
      keeper: { id: 'keeper.' + venue, name: 'Name ' + venue, greeting: 'Hello from ' + venue },
    })),
    residents: QUARTER_RESIDENTS.map(role => ({
      id: 'resident.' + role,
      role,
      name: 'Name ' + role,
      greeting: 'Hello from ' + role,
    })),
  };
}

describe('what the quarter says in the World', () => {
  it('speaks the practised language an interface language stands for', () => {
    expect(languages.map(practiceLanguageOf)).toEqual(['fr', 'en', 'es', 'de', 'it', 'zh-CN']);
  });

  it('gives every character of the World its name and greeting, every venue its sign', () => {
    const speech = quarterSpeechOf(cast('de'));
    expect(speech.language).toBe('de');
    for (const person of QUARTER_FOLK) {
      const role = person.id.split('.')[1];
      expect(speech.people[person.id], person.id).toEqual({
        name: 'Name ' + role,
        greeting: 'Hello from ' + role,
      });
    }
    expect(speech.signs.cafe).toBe('Sign cafe');
    expect(Object.keys(speech.signs)).toHaveLength(18);
  });
});

describe('what a resident of the square offers in the World', () => {
  const t = (key: string, vars?: Record<string, unknown>) =>
    vars ? key + ':' + JSON.stringify(vars) : key;

  it('is a conversation with them, by their name once the quarter speaks', () => {
    const speech = quarterSpeechOf(cast('fr'));
    expect(talkLabel('resident.painter', speech, t)).toBe(
      'world.quarter_folk.talk:{"name":"Name painter"}'
    );
  });

  it('says what they do while the quarter has no words yet', () => {
    expect(talkLabel('resident.retiree', null, t)).toBe('languageQuarter.residents.retiree');
  });

  it('opens the quarter on a conversation with them', () => {
    expect(encounterActivity('resident.tourist')).toEqual({
      kind: 'workspace',
      id: 'language',
      npc: 'resident.tourist',
    });
  });
});
