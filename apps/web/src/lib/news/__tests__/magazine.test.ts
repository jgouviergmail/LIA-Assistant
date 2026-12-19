import { describe, expect, it } from 'vitest';
import { item as base } from '@/components/news/__tests__/fixtures';
import {
  composeMagazine,
  type MagazineColumns,
  type MagazineModule,
  type MagazineStory,
} from '@/lib/news/magazine';
import type { NewsItem } from '@/types/news';

const COLUMNS: readonly MagazineColumns[] = [3, 4];

function article(index: number, hasImage: boolean | null): NewsItem {
  const id = `article-${index}`;
  return {
    ...base,
    id,
    has_image: hasImage,
    ref: { article_id: id, revision_id: `revision-${index}` },
    title: `Title ${index}`,
  };
}

/** A page of `count` articles; each pictured unless `pictured` says otherwise. */
function page(count: number, pictured: (index: number) => boolean | null = () => true) {
  return Array.from({ length: count }, (_, index) => article(index, pictured(index)));
}

function stories(modules: readonly MagazineModule[]): MagazineStory[] {
  return modules.flatMap(part => part.rows.flatMap(row => row.cells.flatMap(cell => cell.stories)));
}

const counts = (modules: readonly MagazineModule[]) => modules.map(part => stories([part]).length);

describe('a magazine composed from a page of the feed', () => {
  it('keeps every article once, in the feed’s order', () => {
    for (const columns of COLUMNS) {
      for (let count = 0; count <= 100; count += 1) {
        const items = page(count);
        const shown = stories(composeMagazine(items, columns)).map(story => story.item);
        expect(shown).toHaveLength(count);
        shown.forEach((one, index) => expect(one).toBe(items[index]));
      }
    }
  });

  it('fills every row exactly, with no empty cell', () => {
    for (const columns of COLUMNS) {
      for (let count = 1; count <= 100; count += 1) {
        for (const part of composeMagazine(page(count), columns)) {
          expect(part.rows.length).toBeGreaterThan(0);
          for (const row of part.rows) {
            expect(row.tracks).toBeGreaterThanOrEqual(1);
            expect(row.tracks).toBeLessThanOrEqual(columns);
            let next = 1;
            for (const cell of row.cells) {
              expect(cell.start).toBe(next);
              expect(cell.span).toBeGreaterThanOrEqual(1);
              expect(cell.stories.length).toBeGreaterThan(0);
              // A brief stands alone in its cell: no column of briefs ends above another.
              if (cell.stories[0].role === 'brief') expect(cell.stories).toHaveLength(1);
              next += cell.span;
            }
            expect(next - 1).toBe(row.tracks);
          }
        }
      }
    }
  });

  it('opens with the front, then follows its rhythm to the end of the page', () => {
    const three = composeMagazine(page(30), 3);
    expect(three.map(part => part.kind)).toEqual([
      'front',
      'feature',
      'columns',
      'briefs',
      'feature',
      'columns',
      'briefs',
    ]);
    expect(counts(three)).toEqual([7, 3, 3, 6, 3, 3, 5]);
    // At four columns the two last articles join the briefs before them.
    const four = composeMagazine(page(30), 4);
    expect(four.map(part => part.kind)).toEqual(['front', 'feature', 'columns', 'briefs']);
    expect(counts(four)).toEqual([11, 5, 4, 10]);
    const hundred = composeMagazine(page(100), 4);
    expect(hundred.at(-1)?.kind).toBe('columns');
    expect(counts(hundred).at(-1)).toBe(4);
    expect(composeMagazine([], 3)).toEqual([]);
  });

  it('gives the front its lead, its side stories and its row', () => {
    const [front] = composeMagazine(page(30), 3);
    const [top, bottom] = front.rows;
    expect(top.tracks).toBe(3);
    expect(top.cells.map(cell => [cell.start, cell.span])).toEqual([
      [1, 2],
      [3, 1],
    ]);
    expect(top.cells[0].stories.map(story => story.role)).toEqual(['lead']);
    expect(top.cells[1].stories.map(story => story.role)).toEqual(['side', 'side', 'side']);
    expect(bottom.tracks).toBe(3);
    expect(bottom.cells.map(cell => cell.stories.map(story => story.role))).toEqual([
      ['column'],
      ['column'],
      ['column'],
    ]);
    const [wide] = composeMagazine(page(30), 4);
    expect(wide.rows[0].cells.map(cell => [cell.start, cell.span])).toEqual([
      [1, 2],
      [3, 1],
      [4, 1],
    ]);
    expect(wide.rows[1].tracks).toBe(4);
    expect(wide.rows[1].cells).toHaveLength(4);
  });

  it('closes the front with briefs when too few articles are left for a row of pictures', () => {
    // 1 + 3 side stories + 2: a row of two pictures would leave the third column empty.
    const [front] = composeMagazine(page(6), 3);
    expect(front.rows.map(row => row.tracks)).toEqual([3, 2]);
    expect(
      stories([front])
        .slice(4)
        .map(story => [story.role, story.visual])
    ).toEqual([
      ['brief', null],
      ['brief', null],
    ]);
  });

  it('opens a short selection with its lead across the sheet', () => {
    for (const columns of COLUMNS) {
      const [alone] = composeMagazine(page(1), columns);
      expect(alone.rows).toHaveLength(1);
      expect(alone.rows[0].tracks).toBe(columns);
      expect(alone.rows[0].cells[0]).toMatchObject({ start: 1, span: columns });
      expect(alone.rows[0].cells[0].stories[0]).toMatchObject({ role: 'lead', visual: 'beside' });
    }
    const [three] = composeMagazine(page(3), 3);
    expect(three.rows.map(row => row.tracks)).toEqual([3, 2]);
    const [two] = composeMagazine(page(2), 3);
    expect(two.rows[1].cells[0].stories[0]).toMatchObject({ role: 'brief', visual: null });
    const [four] = composeMagazine(page(4), 4);
    // Three left at four columns: briefs, never a row of three half-empty columns.
    expect(four.rows[1].cells.map(cell => cell.stories[0].role)).toEqual([
      'brief',
      'brief',
      'brief',
    ]);
    const [six] = composeMagazine(page(6), 4);
    // Five left at four columns: a row of four briefs, then one across the sheet.
    expect(six.rows.map(row => row.tracks)).toEqual([4, 4, 1]);
    expect(six.rows[1].cells[0].stories[0].role).toBe('brief');
  });

  it('gives a visual to the roles that show one: never to a stacked headline or a brief', () => {
    const [front, feature, columns, briefs] = composeMagazine(page(30), 3);
    expect(front.rows[0].cells[0].stories[0].visual).toBe('above');
    expect(front.rows[0].cells[1].stories.map(story => story.visual)).toEqual([
      'above',
      null,
      null,
    ]);
    expect(front.rows[1].cells.map(cell => cell.stories[0].visual)).toEqual([
      'above',
      'above',
      'above',
    ]);
    expect(feature.rows[0].cells[0].stories[0]).toMatchObject({
      role: 'feature',
      visual: 'beside',
    });
    expect(feature.rows[0].cells[1].stories.map(story => [story.role, story.visual])).toEqual([
      ['stack', null],
      ['stack', null],
    ]);
    expect(columns.rows[0].cells.map(cell => cell.stories[0].visual)).toEqual([
      'above',
      'above',
      'above',
    ]);
    expect(stories([briefs]).map(story => [story.role, story.visual])).toEqual(
      Array.from({ length: 6 }, () => ['brief', null])
    );
  });

  it('composes by place, never by what a source declares: the sheet sets a plate where no picture is', () => {
    // Even articles declare no picture; odd ones were indexed before the fact (`null`).
    const mixed = composeMagazine(
      page(30, index => (index % 2 === 0 ? false : null)),
      3
    );
    const pictured = composeMagazine(page(30), 3);
    const shape = (parts: readonly MagazineModule[]) =>
      stories(parts).map(story => [story.item.id, story.role, story.visual]);
    expect(shape(mixed)).toEqual(shape(pictured));
  });

  it('sets briefs in rows as wide as the sheet, the last one as wide as it holds', () => {
    const last = composeMagazine(page(30), 3).at(-1);
    expect(last?.kind).toBe('briefs');
    expect(last?.rows.map(row => row.tracks)).toEqual([3, 2]);
    expect(last?.rows.flatMap(row => row.cells.map(cell => cell.stories.length))).toEqual([
      1, 1, 1, 1, 1,
    ]);
    expect(stories(last ? [last] : []).map(story => story.item.id)).toEqual([
      'article-25',
      'article-26',
      'article-27',
      'article-28',
      'article-29',
    ]);
    // Joined by the two last articles of a four-column page, in their order.
    const joined = composeMagazine(page(30), 4).at(-1);
    expect(joined?.rows.map(row => row.tracks)).toEqual([4, 4, 2]);
    expect(stories(joined ? [joined] : []).map(story => story.item.id)).toEqual(
      Array.from({ length: 10 }, (_, index) => `article-${20 + index}`)
    );
  });
});
