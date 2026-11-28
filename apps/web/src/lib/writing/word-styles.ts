import type {
  WordBlock,
  WordFormatting,
  WordParagraphFormatting,
  WordStyleSpan,
} from '@/types/writing';

const STYLE_KEYS = [
  'bold',
  'italic',
  'underline',
  'strike',
  'vertical',
  'font_size',
  'color',
  'highlight',
] as const;

export function sameWordFormatting(
  left?: WordFormatting | null,
  right?: WordFormatting | null
): boolean {
  return STYLE_KEYS.every(key => (left?.[key] ?? null) === (right?.[key] ?? null));
}

export function sameWordStyles(
  left: readonly WordStyleSpan[] = [],
  right: readonly WordStyleSpan[] = []
): boolean {
  return (
    left.length === right.length &&
    left.every(
      (span, index) =>
        span.start === right[index].start &&
        span.end === right[index].end &&
        sameWordFormatting(span.formatting, right[index].formatting)
    )
  );
}

export function sameWordParagraph(
  left?: WordParagraphFormatting | null,
  right?: WordParagraphFormatting | null
): boolean {
  return (['alignment', 'heading', 'list_kind', 'line_spacing'] as const).every(
    key => (left?.[key] ?? null) === (right?.[key] ?? null)
  );
}

/** Include unstyled gaps so a partial range can never become a whole-paragraph command. */
export function wordSegments(block: WordBlock): WordStyleSpan[] {
  const spans: WordStyleSpan[] = [];
  let end = 0;
  for (const span of block.styles ?? []) {
    if (span.start > end)
      spans.push({ start: end, end: span.start, formatting: block.formatting ?? {} });
    spans.push({ ...span, formatting: { ...block.formatting, ...span.formatting } });
    end = span.end;
  }
  if (end < block.text.length)
    spans.push({ start: end, end: block.text.length, formatting: block.formatting ?? {} });
  return spans;
}

function appendSpan(spans: WordStyleSpan[], span: WordStyleSpan) {
  if (span.start >= span.end || !Object.values(span.formatting).some(value => value != null))
    return;
  const last = spans.at(-1);
  if (last && last.end === span.start && sameWordFormatting(last.formatting, span.formatting)) {
    last.end = span.end;
  } else spans.push({ ...span });
}

export function formatWordSelection(
  block: WordBlock,
  start: number,
  end: number,
  formatting: WordFormatting
): WordBlock {
  if (!block.editable || start < 0 || start >= end || end > block.text.length) return block;
  const styles: WordStyleSpan[] = [];
  for (const span of wordSegments(block)) {
    if (span.end <= start || span.start >= end) {
      appendSpan(styles, span);
      continue;
    }
    appendSpan(styles, { ...span, end: start });
    appendSpan(styles, {
      start: Math.max(start, span.start),
      end: Math.min(end, span.end),
      formatting: { ...span.formatting, ...formatting },
    });
    appendSpan(styles, { ...span, start: end });
  }
  return { ...block, styles };
}

export function wordSelectionFormatting(
  block: WordBlock,
  start: number,
  end: number
): WordFormatting {
  const selected = wordSegments(block).filter(span => span.start < end && span.end > start);
  const common: WordFormatting = { ...selected[0]?.formatting };
  for (const key of STYLE_KEYS) {
    if (!selected.every(span => span.formatting[key] === common[key])) delete common[key];
  }
  return common;
}

/** Find the changed interval without admitting half of a surrogate pair. */
function textChangeBounds(before: string, after: string) {
  let prefix = 0;
  while (prefix < Math.min(before.length, after.length) && before[prefix] === after[prefix])
    prefix++;
  // A shared high surrogate is not a shared character (for example two different emoji).
  if (prefix > 0 && /[\uD800-\uDBFF]/.test(before[prefix - 1])) prefix--;
  let suffix = 0;
  while (
    suffix < Math.min(before.length, after.length) - prefix &&
    before[before.length - suffix - 1] === after[after.length - suffix - 1]
  )
    suffix++;
  if (suffix > 0 && /[\uDC00-\uDFFF]/.test(before[before.length - suffix])) suffix--;
  const end = before.length - suffix;
  const insertedEnd = after.length - suffix;
  return { prefix, end, insertedEnd };
}

/** Twin of the API's style_ranges: saved and unsaved edits use identical anchoring. */
export function rebaseWordRanges<S extends { start: number; end: number }>(
  before: string,
  after: string,
  spans: readonly S[]
): S[] {
  if (before === after) return [...spans];
  const { prefix, end, insertedEnd } = textChangeBounds(before, after);
  const delta = insertedEnd - end;
  const result: S[] = [];
  for (const span of spans) {
    const inherits = span.start <= prefix && prefix < span.end;
    const left =
      span.start < prefix || inherits ? span.start : Math.max(prefix, span.start + delta);
    let right = span.end > end ? span.end + delta : Math.min(prefix, span.end);
    if (inherits) right = Math.max(right, insertedEnd);
    if (left < right) result.push({ ...span, start: left, end: right });
  }
  return result;
}

export function rebaseWordStyles(
  before: string,
  after: string,
  spans: readonly WordStyleSpan[]
): WordStyleSpan[] {
  const result: WordStyleSpan[] = [];
  for (const span of rebaseWordRanges(before, after, spans)) appendSpan(result, span);
  return result;
}
