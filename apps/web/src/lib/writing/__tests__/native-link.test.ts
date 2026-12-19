import { expect, it } from 'vitest';
import type { SelectionTarget, TextTarget } from 'superdoc/ui';
import { linkUnder, paragraphLinks, selectedSegments, type NativeHyperlink } from '../native-link';

function link(href: string | undefined, from: [string, number], to: [string, number]) {
  const hyperlink = {
    id: `link-${from.join('-')}`,
    handle: { ref: 'ref', refStability: 'ephemeral', targetKind: 'text' },
    address: {
      kind: 'inline',
      nodeType: 'hyperlink',
      anchor: {
        start: { blockId: from[0], offset: from[1] },
        end: { blockId: to[0], offset: to[1] },
      },
    },
    properties: href === undefined ? {} : { href },
  } satisfies NativeHyperlink;
  return hyperlink;
}

const segment = (blockId: string, start: number, end: number) => ({
  blockId,
  range: { start, end },
});

it('finds the link a selection shares a character with, and none beside it', () => {
  const links = [link('https://example.org/plan', ['P1', 0], ['P1', 8])];
  expect(linkUnder(links, [segment('P1', 2, 5)])).toBe('https://example.org/plan');
  expect(linkUnder(links, [segment('P1', 6, 20)])).toBe('https://example.org/plan');
  // Touching its end without sharing a character, or in another paragraph: no link.
  expect(linkUnder(links, [segment('P1', 8, 12)])).toBeNull();
  expect(linkUnder(links, [segment('P2', 0, 5)])).toBeNull();
});

it("finds the link a caret stands in or on the edge of, as the engine's own toolbar does", () => {
  const links = [link('https://example.org/plan', ['P1', 4], ['P1', 12])];
  for (const at of [4, 8, 12]) expect(linkUnder(links, [segment('P1', at, at)])).not.toBeNull();
  for (const at of [3, 13]) expect(linkUnder(links, [segment('P1', at, at)])).toBeNull();
});

it('meets a link across paragraphs past its start or before its end', () => {
  const links = [link('mailto:someone@example.test', ['P1', 10], ['P2', 4])];
  expect(linkUnder(links, [segment('P1', 0, 11)])).toBe('mailto:someone@example.test');
  expect(linkUnder(links, [segment('P2', 3, 9)])).toBe('mailto:someone@example.test');
  expect(linkUnder(links, [segment('P1', 0, 10)])).toBeNull();
  expect(linkUnder(links, [segment('P2', 4, 9)])).toBeNull();
});

it('claims no link where the one under the selection has no address', () => {
  const internal = link(undefined, ['P1', 0], ['P1', 8]);
  const blank = link('  ', ['P1', 0], ['P1', 8]);
  expect(linkUnder([internal, blank], [segment('P1', 2, 3)])).toBeNull();
  expect(linkUnder([], [segment('P1', 2, 3)])).toBeNull();
  expect(linkUnder([link('https://a.example', ['P1', 0], ['P1', 8])], [])).toBeNull();
});

it('lists every hyperlink of a paragraph, page after page, whether the engine answers at once or later', async () => {
  const all = [0, 1, 2, 3, 4].map(at =>
    link(`https://example.org/${at}`, ['P1', at * 10], ['P1', at * 10 + 5])
  );
  const queries: unknown[] = [];
  const lister = {
    list(query: { offset?: number }) {
      queries.push(query);
      const offset = query.offset ?? 0;
      const items = all.slice(offset, offset + 2);
      const page = {
        evaluatedRevision: 'r1',
        total: all.length,
        items,
        page: { limit: 2, offset, returned: items.length },
      };
      return offset === 0 ? page : Promise.resolve(page);
    },
  };
  const within = { kind: 'block', nodeType: 'paragraph', nodeId: 'P1' } as const;
  expect(await paragraphLinks(lister, within)).toEqual(all);
  expect(queries).toEqual([0, 2, 4].map(offset => ({ within, offset })));
  // A listing that stops answering items ends the reading instead of asking forever.
  const stuck = {
    list: () => ({
      evaluatedRevision: 'r1',
      total: 9,
      items: [],
      page: { limit: 2, offset: 0, returned: 0 },
    }),
  };
  expect(await paragraphLinks(stuck, within)).toEqual([]);
});

it('reads the stretches the engine resolved, else the one paragraph both ends stand in', () => {
  const resolved: TextTarget = {
    kind: 'text',
    segments: [segment('P1', 3, 30), segment('P2', 0, 7)],
  };
  const within = (start: [string, number], end: [string, number]): SelectionTarget => ({
    kind: 'selection',
    start: { kind: 'text', blockId: start[0], offset: start[1] },
    end: { kind: 'text', blockId: end[0], offset: end[1] },
  });
  expect(selectedSegments(resolved, within(['P1', 3], ['P2', 7]))).toEqual(resolved.segments);
  // A caret, and a range written backwards, inside one paragraph.
  expect(selectedSegments(null, within(['P1', 5], ['P1', 5]))).toEqual([segment('P1', 5, 5)]);
  expect(selectedSegments(null, within(['P1', 9], ['P1', 2]))).toEqual([segment('P1', 2, 9)]);
  // Across paragraphs the engine did not resolve, or nothing selected: nothing to tell.
  expect(selectedSegments(null, within(['P1', 3], ['P2', 7]))).toEqual([]);
  expect(selectedSegments(null, null)).toEqual([]);
});
