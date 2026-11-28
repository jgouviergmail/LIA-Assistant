import { describe, expect, it } from 'vitest';

import type { NotebookEntry } from '@/types/language';
import { choiceOptions, clozeOf, reviewMode } from '../review';

function entry(overrides: Partial<NotebookEntry> = {}): NotebookEntry {
  return {
    id: 'e1',
    language: 'it',
    kind: 'word',
    term: 'il binario',
    gloss: 'the platform',
    example: 'Il treno parte dal binario tre.',
    note: '',
    origin: 'debrief',
    source_attempt_id: null,
    status: 'review',
    due_at: '2026-11-19T08:00:00Z',
    last_review_at: '2026-11-12T08:00:00Z',
    reps: 4,
    lapses: 0,
    revision: 1,
    created_at: '2026-11-01T08:00:00Z',
    ...overrides,
  };
}

const POOL = [
  entry({ id: 'p1', term: 'la stazione' }),
  entry({ id: 'p2', term: 'il biglietto' }),
  entry({ id: 'p3', term: 'la coincidenza' }),
  entry({ id: 'p4', term: 'Che ore sono?', kind: 'expression' }),
];

describe('how an entry is reviewed', () => {
  it('asks to recognise a word still being learned, among others of its kind', () => {
    expect(reviewMode(entry({ status: 'learning' }), POOL, 0)).toBe('choice');
  });

  it('asks to write a word already learned, from its example when it holds it', () => {
    expect(reviewMode(entry(), POOL, 0)).toBe('cloze');
    expect(reviewMode(entry({ example: '' }), POOL, 0)).toBe('typing');
  });

  it('alternates the two recalls so a long review is not one exercise repeated', () => {
    expect(reviewMode(entry(), POOL, 1)).toBe('typing');
  });

  it('turns a grammar point or a custom into a card to recall, never a word to type', () => {
    expect(reviewMode(entry({ kind: 'grammar', status: 'review' }), POOL, 0)).toBe('flashcard');
    expect(reviewMode(entry({ kind: 'culture', status: 'learning' }), POOL, 0)).toBe('flashcard');
  });

  it('falls back to a card when too few others of its kind can stand beside it', () => {
    expect(reviewMode(entry({ status: 'new' }), POOL.slice(0, 1), 0)).toBe('flashcard');
  });
});

describe('the gap an example leaves', () => {
  it('blanks the word as the example writes it, its article aside', () => {
    expect(clozeOf(entry())).toEqual({
      before: 'Il treno parte dal ',
      answer: 'binario',
      after: ' tre.',
    });
  });

  it('blanks a whole expression when the example holds it as written', () => {
    const expression = entry({ term: 'Che ore sono?', example: 'Scusi, che ore sono? Ho fretta.' });

    expect(clozeOf(expression)).toEqual({
      before: 'Scusi, ',
      answer: 'che ore sono?',
      after: ' Ho fretta.',
    });
  });

  it('blanks whole words only, never a word inside another', () => {
    const cat = entry({ language: 'en', term: 'the cat', example: 'The category is wide.' });

    expect(clozeOf(cat)).toBeNull();
  });

  it('leaves no gap where the example does not hold the word', () => {
    expect(clozeOf(entry({ example: 'Il treno è in ritardo.' }))).toBeNull();
    expect(clozeOf(entry({ example: '' }))).toBeNull();
  });

  it('finds a word without spaces where the language writes none', () => {
    const chinese = entry({ language: 'zh-CN', term: '站台', example: '请问在哪个站台上车？' });

    expect(clozeOf(chinese)).toEqual({ before: '请问在哪个', answer: '站台', after: '上车？' });
  });
});

describe('the options of a choice', () => {
  it('holds the term and three others of its kind, the same order for the same entry', () => {
    const first = choiceOptions(entry(), POOL);
    const again = choiceOptions(entry(), POOL);

    expect(first).toHaveLength(4);
    expect(first).toContain('il binario');
    expect(first).not.toContain('Che ore sono?');
    expect(again).toEqual(first);
  });

  it('never mixes kinds, whatever order the others come in', () => {
    // Two words and three expressions: three slots could only be filled by expressions.
    const mixed = [
      entry({ id: 'w1', term: 'la stazione' }),
      entry({ id: 'w2', term: 'il biglietto' }),
      entry({ id: 'x1', term: 'Che ore sono?', kind: 'expression' }),
      entry({ id: 'x2', term: 'Non fa niente', kind: 'expression' }),
      entry({ id: 'x3', term: 'A che ora parte?', kind: 'expression' }),
    ];

    expect(choiceOptions(entry(), mixed)).toEqual(
      expect.arrayContaining(['il binario', 'la stazione', 'il biglietto'])
    );
    expect(choiceOptions(entry(), mixed)).toHaveLength(3);
  });

  it('never offers the term twice, nor an entry under its own words', () => {
    const options = choiceOptions(entry(), [...POOL, entry({ id: 'twin', term: 'Il binario' })]);

    expect(options.filter(option => option.toLowerCase() === 'il binario')).toHaveLength(1);
  });
});
