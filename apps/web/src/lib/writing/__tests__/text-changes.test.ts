import { describe, expect, it } from 'vitest';
import { describeTextChanges, type WritingChangeSpan } from '../text-changes';

/** The first text, written back from the second and its changes: what the changes must say. */
function restored(after: string, spans: readonly WritingChangeSpan[]): string {
  let text = '';
  let at = 0;
  for (const span of spans) {
    text += after.slice(at, span.start) + span.removed;
    at = span.end;
  }
  return text + after.slice(at);
}

/** A page of prose: every sentence names itself, while its other words repeat all along. */
function page(sentences: number, rewrite: Readonly<Record<number, string>> = {}): string {
  return Array.from(
    { length: sentences },
    (_, index) =>
      rewrite[index] ?? `Sentence ${index} of the report says that the work goes on as planned.`
  ).join('\n');
}

describe('changes between two long texts', () => {
  it('keeps corrections a page apart as separate changes, each at its own place', () => {
    const before = page(400);
    const after = page(400, {
      12: 'Sentence 12 of the report says that the work goes on as agreed.',
      230: 'Sentence 230 of the report says that the works go on as planned.',
      388: 'Sentence 388 of the memo says that the work goes on as planned.',
    });

    const spans = describeTextChanges(before, after);

    expect(spans.map(span => [span.removed, after.slice(span.start, span.end)])).toEqual([
      ['planned', 'agreed'],
      ['work', 'works'],
      ['goes', 'go'],
      ['report', 'memo'],
    ]);
    expect(restored(after, spans)).toBe(before);
  });

  it('tells a paragraph added far from a correction, and a paragraph removed, where they are', () => {
    const before = page(300);
    const lines = page(300, { 40: 'Sentence 40 of the report says nothing.' }).split('\n');
    lines.splice(250, 1);
    lines.splice(120, 0, 'A paragraph nobody had written before.');
    const after = lines.join('\n');

    const spans = describeTextChanges(before, after);

    expect(
      spans.map(span => [span.removed.trim(), after.slice(span.start, span.end).trim()])
    ).toEqual([
      ['that the work goes on as planned', 'nothing'],
      ['', 'A paragraph nobody had written before.'],
      // A removed line is cut where its neighbours' words stop matching, not at its break.
      ['of the report says that the work goes on as planned.\nSentence 250', ''],
    ]);
    expect(restored(after, spans)).toBe(before);
  });

  it('stays exact when paragraphs changed places', () => {
    const lines = page(300).split('\n');
    const before = lines.join('\n');
    const moved = [...lines.slice(0, 20), ...lines.slice(200, 260), ...lines.slice(20, 200)];
    const after = [...moved, ...lines.slice(260)].join('\n');

    const spans = describeTextChanges(before, after);

    expect(spans.length).toBeGreaterThan(0);
    expect(restored(after, spans)).toBe(before);
  });

  it('tells one change when two long passages share no word to be cut at', () => {
    const before = Array.from({ length: 400 }, () => 'same words again').join('\n');
    const after = `new opening\n${before}\nnew ending`;
    const rewritten = after.replaceAll('again', 'anew');

    const spans = describeTextChanges(before, rewritten);

    expect(spans).toHaveLength(1);
    expect(restored(rewritten, spans)).toBe(before);
  });
});

describe('changes between two texts', () => {
  it('marks two isolated fixes while preserving their common words and Unicode offsets', () => {
    expect(describeTextChanges('café then naïve', 'tea then wise', 3)).toEqual([
      { start: 3, end: 6, removed: 'café' },
      { start: 12, end: 16, removed: 'naïve' },
    ]);
  });

  it('shows a deletion at its actual position among repeated words', () => {
    expect(describeTextChanges('Keep keep keep', 'Keep keep')).toEqual([
      { start: 9, end: 9, removed: ' keep' },
    ]);
  });

  it('keeps a shared word between removed and inserted lines', () => {
    const before = 'Titre\nNote obsolète.\nLivraison lundi.\nSignature.';
    const after = 'Titre\nLivraison mardi.\nValidation requise.\nSignature.';
    const spans = describeTextChanges(before, after);
    expect(spans.map(span => span.removed.trim()).filter(Boolean)).toEqual([
      'Note obsolète.',
      'lundi',
    ]);
    expect(spans.map(span => after.slice(span.start, span.end).trim()).filter(Boolean)).toEqual([
      'mardi.\nValidation requise',
    ]);
  });

  it('says nothing for an identical text and one span for a pure insertion', () => {
    expect(describeTextChanges('Same words', 'Same words')).toEqual([]);
    expect(describeTextChanges('A word', 'A short word')).toEqual([
      { start: 2, end: 8, removed: '' },
    ]);
  });

  it('keeps one span when the texts are too long to align word by word', () => {
    const before = Array.from({ length: 300 }, (_, index) => `old${index}`).join(' ');
    const after = Array.from({ length: 300 }, (_, index) => `new${index}`).join(' ');
    const spans = describeTextChanges(before, after);
    expect(spans).toHaveLength(1);
    expect(spans[0]).toMatchObject({ start: 0, end: after.length, removed: before });
  });
});
