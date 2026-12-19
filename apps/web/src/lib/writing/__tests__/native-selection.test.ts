import { expect, it } from 'vitest';
import type { SelectionTarget } from 'superdoc/ui';
import {
  nativeDrawnTarget,
  nativePointAt,
  nativeRangeSelected,
  nativeWordTarget,
  nativeWritingSelection,
} from '../native-selection';

const blocks = [{ id: 0, text: 'One 🌿 two', heading: null, editable: true }];
const anchors = [
  { node_id: 'A0000001', block_id: 0, start: 0, end: 4 },
  { node_id: 'A0000002', block_id: 0, start: 4, end: 10 },
];
const target: SelectionTarget = {
  kind: 'selection',
  start: { kind: 'text', blockId: 'A0000001', offset: 1 },
  end: { kind: 'text', blockId: 'A0000002', offset: 2 },
};

it('maps native paragraph partitions and UTF-16 without searching for repeated text', () => {
  expect(nativeWritingSelection(target, 'ne \n🌿', anchors, blocks)).toEqual({
    blockId: 0,
    start: 1,
    end: 6,
    sectionStart: 0,
    sectionEnd: 10,
  });
});

it('refuses a stale, ambiguous or mismatching selection instead of applying it elsewhere', () => {
  expect(nativeWritingSelection(target, 'stale text', anchors, blocks)).toBeNull();
  expect(nativeWritingSelection(target, 'ne \n🌿', [...anchors, anchors[0]], blocks)).toBeNull();
  expect(
    nativeWritingSelection(
      { ...target, end: { kind: 'text', blockId: 'unknown', offset: 2 } },
      '',
      anchors,
      blocks
    )
  ).toBeNull();
});

it('normalizes a backward selection and keeps its exact range across distinct logical blocks', () => {
  const paragraphs = [
    { id: 3, text: 'First', heading: null, editable: true },
    { id: 9, text: '🌿 last', heading: null, editable: true },
  ];
  const map = [
    { node_id: 'A0000003', block_id: 3, start: 0, end: 5 },
    { node_id: 'A0000009', block_id: 9, start: 0, end: 7 },
  ];
  expect(
    nativeWritingSelection(
      {
        kind: 'selection',
        start: { kind: 'text', blockId: 'A0000009', offset: 2 },
        end: { kind: 'text', blockId: 'A0000003', offset: 2 },
      },
      'rst\n🌿',
      map,
      paragraphs
    )
  ).toEqual({
    blockId: 3,
    endBlockId: 9,
    start: 2,
    end: 2,
    sectionStart: 0,
    sectionEnd: 5,
  });
});

it('binds what the editor really quotes: its paragraphs parted by one space', () => {
  const paragraphs = [
    { id: 1, text: 'First one. ', heading: null, editable: true },
    { id: 2, text: '', heading: null, editable: true },
    { id: 3, text: 'Last cell', heading: null, editable: true },
  ];
  const map = [
    { node_id: 'B0000001', block_id: 1, start: 0, end: 11 },
    { node_id: 'B0000002', block_id: 2, start: 0, end: 0 },
    { node_id: 'B0000003', block_id: 3, start: 0, end: 9 },
  ];
  const across = (from: number, to: string, offset: number): SelectionTarget => ({
    kind: 'selection',
    start: { kind: 'text', blockId: 'B0000001', offset: from },
    end: { kind: 'text', blockId: to, offset },
  });
  // Measured on the engine: a whole paragraph taken through its end stops at the next one.
  expect(nativeWritingSelection(across(0, 'B0000002', 0), 'First one.  ', map, paragraphs)).toEqual(
    { blockId: 1, endBlockId: 2, start: 0, end: 0, sectionStart: 0, sectionEnd: 11 }
  );
  expect(nativeWritingSelection(across(6, 'B0000003', 4), 'one.   Last', map, paragraphs)).toEqual({
    blockId: 1,
    endBlockId: 3,
    start: 6,
    end: 4,
    sectionStart: 0,
    sectionEnd: 11,
  });
  // One separator per paragraph boundary, and every paragraph's own text stays exact.
  for (const quoted of ['one. Last', 'one.    Last', 'one.  xLast', 'one.   Lost', 'one.   Last!'])
    expect(nativeWritingSelection(across(6, 'B0000003', 4), quoted, map, paragraphs)).toBeNull();
});

it('tells a shown range from a caret, so that an unbound one is never read as nothing', () => {
  expect(nativeRangeSelected(null, '')).toBe(false);
  const caret: SelectionTarget = {
    kind: 'selection',
    start: { kind: 'text', blockId: 'A0000001', offset: 2 },
    end: { kind: 'text', blockId: 'A0000001', offset: 2 },
  };
  expect(nativeRangeSelected(caret, '')).toBe(false);
  expect(nativeRangeSelected(target, 'ne  🌿')).toBe(true);
  // Two empty paragraphs quote nothing but their separator.
  expect(
    nativeRangeSelected({ ...caret, end: { kind: 'text', blockId: 'A0000002', offset: 0 } }, ' ')
  ).toBe(true);
});

it('does not authorize tracked coordinates, absent blocks or out-of-range endpoints', () => {
  expect(nativeWritingSelection(null, '', anchors, blocks)).toBeNull();
  expect(
    nativeWritingSelection({ ...target, coordinateSpace: 'tracked' }, 'ne \n🌿', anchors, blocks)
  ).toBeNull();
  expect(nativeWritingSelection(target, 'ne \n🌿', anchors, [])).toBeNull();
  for (const offset of [-1, 100])
    expect(
      nativeWritingSelection(
        { ...target, end: { kind: 'text', blockId: 'A0000002', offset } },
        '',
        anchors,
        blocks
      )
    ).toBeNull();
  const reverse: SelectionTarget = {
    kind: 'selection',
    start: { kind: 'text', blockId: 'A0000001', offset: 3 },
    end: { kind: 'text', blockId: 'A0000001', offset: 1 },
  };
  expect(nativeWritingSelection(reverse, 'ne', anchors, blocks)).toMatchObject({
    start: 1,
    end: 3,
  });
});

it('binds a whole large document with a linear number of paragraph identity reads', () => {
  const count = 200;
  let reads = 0;
  const paragraphs = Array.from({ length: count }, (_, id) => ({
    get id() {
      reads++;
      return id;
    },
    text: 'x',
    heading: null,
    editable: true,
  }));
  const map = Array.from({ length: count }, (_, id) => ({
    node_id: (id + 1).toString(16).toUpperCase().padStart(8, '0'),
    block_id: id,
    start: 0,
    end: 1,
  }));
  expect(
    nativeWritingSelection(
      {
        kind: 'selection',
        start: { kind: 'text', blockId: map[0].node_id, offset: 0 },
        end: { kind: 'text', blockId: map[count - 1].node_id, offset: 1 },
      },
      paragraphs.map(block => block.text).join('\n'),
      map,
      paragraphs
    )
  ).toMatchObject({
    blockId: 0,
    endBlockId: count - 1,
    start: 0,
    end: 1,
  });
  expect(reads).toBeLessThanOrEqual(count * 4);
});

it('widens what a finger drew to whole words, and a bare caret to its word', () => {
  const paragraphs = [
    { id: 1, text: 'Paragraph 1. A document should', heading: null, editable: true },
    { id: 2, text: 'Paragraph 2. A document should', heading: null, editable: true },
    { id: 3, text: ' … ', heading: null, editable: true },
  ];
  const map = paragraphs.map(block => ({
    node_id: `C000000${block.id}`,
    block_id: block.id,
    start: 0,
    end: block.text.length,
  }));
  const range = (from: [number, number], to: [number, number]): SelectionTarget => ({
    kind: 'selection',
    story: { kind: 'story', storyType: 'body' },
    captureState: 'stale-capture',
    start: { kind: 'text', blockId: `C000000${from[0]}`, offset: from[1] },
    end: { kind: 'text', blockId: `C000000${to[0]}`, offset: to[1] },
  });
  // A press in the middle of « Paragraph »: the caret becomes the word.
  expect(nativeWordTarget(range([1, 7], [1, 7]), '', map, paragraphs)).toEqual({
    kind: 'selection',
    story: { kind: 'story', storyType: 'body' },
    start: { kind: 'text', blockId: 'C0000001', offset: 0 },
    end: { kind: 'text', blockId: 'C0000001', offset: 9 },
  });
  // Drawn from inside « Paragraph » to inside the next paragraph's « document ».
  const quoted = `${paragraphs[0].text.slice(7)} ${paragraphs[1].text.slice(0, 18)}`;
  expect(nativeWordTarget(range([1, 7], [2, 18]), quoted, map, paragraphs)).toMatchObject({
    start: { blockId: 'C0000001', offset: 0 },
    end: { blockId: 'C0000002', offset: 23 },
  });
  // Drawn backwards: the same range, written forwards.
  expect(nativeWordTarget(range([2, 18], [1, 7]), quoted, map, paragraphs)).toMatchObject({
    start: { blockId: 'C0000001', offset: 0 },
    end: { blockId: 'C0000002', offset: 23 },
  });
  // Already on word edges, unbound, or with no word to take: nothing is applied.
  expect(nativeWordTarget(range([1, 0], [1, 9]), 'Paragraph', map, paragraphs)).toBeNull();
  expect(nativeWordTarget(range([1, 7], [2, 18]), 'other text', map, paragraphs)).toBeNull();
  expect(nativeWordTarget(range([3, 1], [3, 1]), '', map, paragraphs)).toBeNull();
  expect(nativeWordTarget(null, '', map, paragraphs)).toBeNull();
});

it('draws from the pressed word to the point the finger reached, the word kept in either direction', () => {
  const map = [1, 2, 3].map(id => ({ node_id: `C000000${id}`, block_id: id, start: 0, end: 30 }));
  const point = (block: number, offset: number) =>
    ({ kind: 'text', blockId: `C000000${block}`, offset }) as const;
  const story = { kind: 'story', storyType: 'body' } as const;
  // « document » pressed in the second paragraph.
  const pressed: SelectionTarget = {
    kind: 'selection',
    story,
    start: point(2, 15),
    end: point(2, 23),
  };
  // Forwards, to the next paragraph: from the word's start to the finger.
  expect(nativeDrawnTarget(pressed, point(3, 4), map)).toEqual({
    kind: 'selection',
    story,
    start: point(2, 15),
    end: point(3, 4),
  });
  // Backwards, earlier in its paragraph or in the paragraph before: the word's end stays.
  expect(nativeDrawnTarget(pressed, point(2, 3), map)).toEqual({
    kind: 'selection',
    story,
    start: point(2, 3),
    end: point(2, 23),
  });
  expect(nativeDrawnTarget(pressed, point(1, 20), map)).toMatchObject({
    start: point(1, 20),
    end: point(2, 23),
  });
  // Back inside the word: what is left is widened to the word when the finger lifts.
  expect(nativeDrawnTarget(pressed, point(2, 18), map)).toMatchObject({
    start: point(2, 15),
    end: point(2, 18),
  });
  // A paragraph the page does not bind cannot be ordered: it is taken as reached forward.
  expect(nativeDrawnTarget(pressed, point(9, 2), map)).toMatchObject({
    start: point(2, 15),
    end: point(9, 2),
  });
});

it('finds the paragraph of the page a place of the saved text stands in', () => {
  // The block is written as two physical paragraphs: « One  » then « 🌿 two ».
  expect(nativePointAt({ blockId: 0, offset: 1 }, anchors)).toEqual({
    kind: 'text',
    blockId: 'A0000001',
    offset: 1,
  });
  expect(nativePointAt({ blockId: 0, offset: 7 }, anchors)).toEqual({
    kind: 'text',
    blockId: 'A0000002',
    offset: 3,
  });
  // Where the two meet, the place opens the second paragraph, at its first character.
  expect(nativePointAt({ blockId: 0, offset: 4 }, anchors)).toEqual({
    kind: 'text',
    blockId: 'A0000002',
    offset: 0,
  });
  // The end of the block is the end of its last paragraph.
  expect(nativePointAt({ blockId: 0, offset: 10 }, anchors)).toEqual({
    kind: 'text',
    blockId: 'A0000002',
    offset: 6,
  });
});

it('places nothing where the page is not bound to the saved text', () => {
  expect(nativePointAt({ blockId: 3, offset: 0 }, anchors)).toBeNull();
  expect(nativePointAt({ blockId: 0, offset: 11 }, anchors)).toBeNull();
  expect(nativePointAt({ blockId: 0, offset: 2 }, [])).toBeNull();
  // A place of a text document names no paragraph: it is never taken for the first one.
  expect(nativePointAt({ offset: 2 }, anchors)).toBeNull();
});
