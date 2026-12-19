import type { DocumentApi, SelectionTarget, TextTarget } from 'superdoc/ui';

/** A hyperlink as the engine lists it: where it stands in the text, and its properties. */
export type NativeHyperlink = Awaited<
  ReturnType<DocumentApi['hyperlinks']['list']>
>['items'][number];

/** A stretch of the selection inside one paragraph; a caret is a stretch of no length. */
export type SelectedSegment = TextTarget['segments'][number];

type ListQuery = NonNullable<Parameters<DocumentApi['hyperlinks']['list']>[0]>;
type ListResult = ReturnType<DocumentApi['hyperlinks']['list']>;
/** The engine's hyperlink listing, answered at once or from its worker. */
export interface HyperlinkLister {
  list(query: ListQuery): ListResult | Promise<ListResult>;
}

/** Every hyperlink the engine lists in one paragraph, page after page. */
export async function paragraphLinks(
  hyperlinks: HyperlinkLister,
  within: NonNullable<ListQuery['within']>
): Promise<NativeHyperlink[]> {
  const links: NativeHyperlink[] = [];
  for (;;) {
    const page = await hyperlinks.list({ within, offset: links.length });
    links.push(...page.items);
    if (links.length >= page.total || page.items.length === 0) return links;
  }
}

/**
 * The stretches of text a selection covers: the engine's own resolution when it gives one,
 * else, for a caret or a range inside one paragraph, the stretch between its two ends. A range
 * across paragraphs the engine did not resolve covers nothing that could be told exactly.
 */
export function selectedSegments(
  resolved: TextTarget | null,
  selection: SelectionTarget | null
): SelectedSegment[] {
  if (resolved) return [...resolved.segments];
  if (!selection) return [];
  const { start, end } = selection;
  if (start.kind !== 'text' || end.kind !== 'text' || start.blockId !== end.blockId) return [];
  return [
    {
      blockId: start.blockId,
      range: { start: Math.min(start.offset, end.offset), end: Math.max(start.offset, end.offset) },
    },
  ];
}

/** Whether one link shares the selection: a caret inside it or on its edge, a common character. */
function overlaps(link: NativeHyperlink, segment: SelectedSegment): boolean {
  const { start, end } = link.address.anchor;
  const { blockId, range } = segment;
  if (start.blockId !== end.blockId) {
    // A link across paragraphs: the selection meets it past its start, or before its end.
    if (blockId === start.blockId && range.end > start.offset) return true;
    return blockId === end.blockId && range.start < end.offset;
  }
  if (blockId !== start.blockId) return false;
  if (range.start === range.end) return range.start >= start.offset && range.start <= end.offset;
  return Math.max(range.start, start.offset) < Math.min(range.end, end.offset);
}

/**
 * The address of the link the selection stands in, by the rule the engine's own toolbar reads
 * (a caret inside a link or on one of its edges, a range sharing a character with it); the
 * first such link in the order the engine lists them. Null where none has an address.
 */
export function linkUnder(
  links: readonly NativeHyperlink[],
  segments: readonly SelectedSegment[]
): string | null {
  for (const link of links) {
    const href = link.properties.href;
    if (typeof href !== 'string' || href.trim() === '') continue;
    if (segments.some(segment => overlaps(link, segment))) return href;
  }
  return null;
}
