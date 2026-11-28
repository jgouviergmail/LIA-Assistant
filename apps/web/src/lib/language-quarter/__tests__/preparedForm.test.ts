import { describe, expect, it } from 'vitest';

import type { ImmersionProfile, LanguageCatalog } from '@/types/language';
import type { TrainingAttempt } from '@/types/training';
import { EMPTY_TRAINING_PREPARATION } from '@/lib/training-preparation';
import { preparedForm } from '../preparation';

const CATALOG: LanguageCatalog = {
  languages: ['it'],
  levels: ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'],
  variants: { fr: [], en: [], es: [], de: [], it: ['it-IT'], 'zh-CN': [] },
  venues: [
    {
      id: 'cafe',
      culture: 'italian',
      situations: [{ id: 'order_coffee', theme: 'food', level: 'A1' }],
    },
  ],
  residents: [],
};

const PROFILE: ImmersionProfile = {
  language: 'it',
  variant: 'it-IT',
  level: 'B2',
  explanation: 'fr',
  activity: 'situation',
  situation: 'order_coffee',
  custom: null,
  npc: null,
  corrections: 'inline',
  review_targets: [],
  focus: '',
  goals: '',
};

type Session = Pick<TrainingAttempt, 'id' | 'preparation' | 'modality' | 'card' | 'drill'>;

function session(profile: Partial<ImmersionProfile>, extra: Partial<Session> = {}): Session {
  return {
    id: 'session-1',
    preparation: {
      ...EMPTY_TRAINING_PREPARATION,
      title: 'Ordinare',
      goal: 'Un caffè',
      opener: 'actor',
      immersion: { ...PROFILE, ...profile },
    },
    modality: 'written',
    card: null,
    drill: null,
    ...extra,
  };
}

describe('a session opened again in its form', () => {
  it('finds its situation in the catalogue and every setting it was prepared with', () => {
    const form = preparedForm(session({}), CATALOG, { edit: false, liveAvailable: true });
    expect(form?.choice).toEqual({
      activity: 'situation',
      venue: 'cafe',
      situation: { id: 'order_coffee', theme: 'food', level: 'A1' },
    });
    expect(form?.draft).toMatchObject({
      level: 'B2',
      corrections: 'inline',
      modality: 'written',
      opener: 'actor',
    });
    expect(form?.editing).toBeNull();
  });

  it('opens nothing for a situation the catalogue no longer holds', () => {
    expect(
      preparedForm(session({ situation: 'retired' }), CATALOG, { edit: false, liveAvailable: true })
    ).toBeNull();
  });

  it('brings back a situation of one own, a character, an exercise set and its words', () => {
    const custom = { setting: 'Un mercato', objective: 'Comprare' };
    const own = preparedForm(session({ activity: 'custom', situation: null, custom }), CATALOG, {
      edit: false,
      liveAvailable: true,
    });
    expect(own?.choice).toEqual({ activity: 'custom' });
    expect(own?.draft.custom).toEqual(custom);
    const encounter = preparedForm(
      session({ activity: 'encounter', situation: null, npc: 'keeper.cafe' }),
      CATALOG,
      { edit: false, liveAvailable: true }
    );
    expect(encounter?.choice).toEqual({ activity: 'encounter', npc: 'keeper.cafe' });
    const words = [{ entry_id: 'e1', term: 'il binario', gloss: 'le quai' }];
    const drill = preparedForm(
      session({ activity: 'drill', situation: null, focus: 'Gli articoli', review_targets: words }),
      CATALOG,
      { edit: false, liveAvailable: true }
    );
    expect(drill?.draft).toMatchObject({ focus: 'Gli articoli', targets: words });
  });

  it('a new session keeps the voice only where it can open; an edited one keeps its own', () => {
    const spoken = session({}, { modality: 'live' });
    expect(
      preparedForm(spoken, CATALOG, { edit: false, liveAvailable: false })?.draft.modality
    ).toBe('written');
    expect(
      preparedForm(spoken, CATALOG, { edit: true, liveAvailable: false })?.draft.modality
    ).toBe('live');
  });

  it('an edited session says whether it holds a paid card', () => {
    const card: TrainingAttempt['card'] = {
      partner_name: 'Marco',
      partner_role: 'Barista',
      setting: 'Un bar',
      objectives: ['Ordinare'],
      vocabulary: [],
      culture: [],
      starter: '',
    };
    const edited = preparedForm(session({}, { card }), CATALOG, {
      edit: true,
      liveAvailable: true,
    });
    expect(edited).toMatchObject({ editing: 'session-1', prepared: true, from: 'session-1' });
    const copied = preparedForm(session({}, { card }), CATALOG, {
      edit: false,
      liveAvailable: true,
    });
    expect(copied?.prepared).toBe(false);
  });
});
