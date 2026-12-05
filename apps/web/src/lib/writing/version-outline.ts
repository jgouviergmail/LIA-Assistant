/**
 * What a saved Word version changed, read paragraph by paragraph from the two packages
 * themselves (owner request 2026-12-04).
 *
 * The engine marks most of a version's changes on its page as revisions. Some it cannot write
 * as revisions at all (a heading, a list, a picture, a table, a link: measured on the engine,
 * its comparison answers `blocked`), and some it applies without marking them (the pages
 * turned): those are told here, from the paragraphs' own markup, so that the page can show
 * where the version changed whatever the engine could mark. A paragraph is followed from one
 * version to the next by its Word identity (`w14:paraId`), which the editor keeps.
 *
 * Read from what an exporter rewrites without changing what a reader sees, nothing is told:
 * revision-save identifiers, attribute order, proofing marks, the split of a run of words
 * sharing the same formatting (each measured on the engine's own exports, which tell no
 * paragraph of an unchanged document as changed).
 */

const WORD = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
const WORD_2010 = 'http://schemas.microsoft.com/office/word/2010/wordml';
const XML = 'http://www.w3.org/XML/1998/namespace';
const DRAWING = 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing';
const PICTURE = 'http://schemas.openxmlformats.org/drawingml/2006/picture';
const MAIN_PART = 'word/document.xml';
const STYLES_PART = 'word/styles.xml';

/** Elements whose text is the document's own words: kept exactly, spaces included. */
const WORDS = new Set(['t', 'delText', 'instrText', 'delInstrText']);
/** Marks an exporter adds or drops at will: they say nothing of the document. */
const SILENT = new Set(['proofErr', 'lastRenderedPageBreak']);
/** Elements whose `w:id` is a number an exporter renumbers, not a property. */
const NUMBERED = new Set([
  'bookmarkStart',
  'bookmarkEnd',
  'ins',
  'del',
  'moveFrom',
  'moveTo',
  'moveFromRangeStart',
  'moveFromRangeEnd',
  'moveToRangeStart',
  'moveToRangeEnd',
  'rPrChange',
  'pPrChange',
  'sectPrChange',
  'tblPrChange',
  'trPrChange',
  'tcPrChange',
  'numberingChange',
  'commentRangeStart',
  'commentRangeEnd',
  'commentReference',
  'permStart',
  'permEnd',
]);

/** A paragraph of the saved version that the version before it read differently, or lacked. */
export interface OutlinedParagraph {
  /** Its Word identity, the one the page knows it by. */
  id: string;
  /** The version before did not hold it at all. */
  added: boolean;
}

/** What a version changed, in the order its own paragraphs stand. */
export interface VersionOutline {
  /** The paragraphs the saved version changed or added, in the order they stand in it. */
  marked: readonly OutlinedParagraph[];
  /** How many paragraphs of the version before the saved version no longer holds. */
  removed: number;
  /** The pages are set out anew: orientation, size, margins or columns. */
  layout: boolean;
  /** The document's styles (what a heading or a body of text looks like) changed. */
  styles: boolean;
}

/** The paragraphs of one package, each by its identity, with what a reader sees of it. */
export interface PackagePrints {
  /** Every identified paragraph, in document order. */
  order: readonly string[];
  /** What each paragraph reads as, written so that equal means unchanged. */
  prints: ReadonlyMap<string, string>;
  /** How the pages are set out, written the same way; null when the package says nothing. */
  layout: string | null;
}

function u16(bytes: Uint8Array<ArrayBuffer>, at: number): number {
  return bytes[at] | (bytes[at + 1] << 8);
}

function u32(bytes: Uint8Array<ArrayBuffer>, at: number): number {
  return (bytes[at] | (bytes[at + 1] << 8) | (bytes[at + 2] << 16) | (bytes[at + 3] << 24)) >>> 0;
}

async function inflate(data: Uint8Array<ArrayBuffer>): Promise<Uint8Array<ArrayBuffer>> {
  const reader = new ReadableStream<Uint8Array<ArrayBuffer>>({
    start(controller) {
      controller.enqueue(data);
      controller.close();
    },
  })
    .pipeThrough(new DecompressionStream('deflate-raw'))
    .getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (let read = await reader.read(); !read.done; read = await reader.read()) {
    chunks.push(read.value);
    size += read.value.length;
  }
  const whole = new Uint8Array(size);
  let at = 0;
  for (const chunk of chunks) {
    whole.set(chunk, at);
    at += chunk.length;
  }
  return whole;
}

/**
 * One part of a package (a zip archive), uncompressed; null when the archive holds no such
 * part, or holds it in a form this reader does not take (a zip64 archive, an unknown method).
 */
export async function readPackagePart(
  bytes: Uint8Array<ArrayBuffer>,
  name: string
): Promise<Uint8Array<ArrayBuffer> | null> {
  // The end of the central directory: 22 bytes, then a comment of at most 65 535 bytes.
  let end = -1;
  for (let at = bytes.length - 22; at >= Math.max(0, bytes.length - 22 - 0xffff); at--) {
    if (u32(bytes, at) === 0x06054b50) {
      end = at;
      break;
    }
  }
  if (end < 0) return null;
  const entries = u16(bytes, end + 10);
  let at = u32(bytes, end + 16);
  if (entries === 0xffff || at === 0xffffffff) return null;
  const wanted = new TextEncoder().encode(name);
  for (let index = 0; index < entries; index++) {
    if (at + 46 > bytes.length || u32(bytes, at) !== 0x02014b50) return null;
    const method = u16(bytes, at + 10);
    const size = u32(bytes, at + 20);
    const nameLength = u16(bytes, at + 28);
    const skip = nameLength + u16(bytes, at + 30) + u16(bytes, at + 32);
    const local = u32(bytes, at + 42);
    const entry = bytes.subarray(at + 46, at + 46 + nameLength);
    if (entry.length === wanted.length && entry.every((byte, i) => byte === wanted[i])) {
      if (u32(bytes, local) !== 0x04034b50) return null;
      const start = local + 30 + u16(bytes, local + 26) + u16(bytes, local + 28);
      const data = bytes.subarray(start, start + size);
      if (method === 0) return data;
      return method === 8 ? inflate(data) : null;
    }
    at += 46 + skip;
  }
  return null;
}

/** The bytes a retained package is carried as. */
export function packageBytes(base64: string): Uint8Array<ArrayBuffer> {
  const raw = atob(base64);
  const bytes = new Uint8Array(raw.length);
  for (let index = 0; index < raw.length; index++) bytes[index] = raw.charCodeAt(index);
  return bytes;
}

function silentAttribute(owner: Element, attribute: Attr): boolean {
  const { namespaceURI: space, localName: name } = attribute;
  if (space === 'http://www.w3.org/2000/xmlns/' || name.startsWith('rsid')) return true;
  if (space === XML) return name === 'space';
  if (space === WORD_2010) return name === 'paraId' || name === 'textId';
  if (owner.namespaceURI === WORD && NUMBERED.has(owner.localName)) return name === 'id';
  // A drawing's object number is renumbered on every export.
  return name === 'id' && (owner.namespaceURI === DRAWING || owner.namespaceURI === PICTURE);
}

function elementKey(element: Element): string {
  return `${element.namespaceURI ?? ''}|${element.localName}`;
}

function attributesOf(element: Element): string {
  return Array.from(element.attributes)
    .filter(attribute => !silentAttribute(element, attribute))
    .map(attribute => `${attribute.namespaceURI ?? ''}|${attribute.localName}=${attribute.value}`)
    .sort()
    .join(' ');
}

/** A run made of formatting and words alone: its words join the next run formatted alike. */
function plainRun(element: Element): { format: string; words: string } | null {
  if (element.namespaceURI !== WORD || element.localName !== 'r') return null;
  let format = '';
  let words = '';
  for (const child of Array.from(element.children)) {
    if (child.namespaceURI === WORD && child.localName === 'rPr') format = print(child);
    else if (child.namespaceURI === WORD && child.localName === 't') words += child.textContent ?? '';
    else if (!(child.namespaceURI === WORD && SILENT.has(child.localName))) return null;
  }
  return attributesOf(element) === '' ? { format, words } : null;
}

function children(element: Element): string {
  const parts: string[] = [];
  let pending: { format: string; words: string } | null = null;
  const flush = () => {
    if (pending) parts.push(`<run ${pending.format}>${JSON.stringify(pending.words)}</run>`);
    pending = null;
  };
  for (const node of Array.from(element.childNodes)) {
    if (node.nodeType === 3) {
      // Text outside the words is layout of the markup itself.
      if (WORDS.has(element.localName)) parts.push(JSON.stringify(node.nodeValue ?? ''));
      continue;
    }
    if (node.nodeType !== 1) continue;
    const child = node as Element;
    if (child.namespaceURI === WORD && SILENT.has(child.localName)) continue;
    const run = plainRun(child);
    if (run && pending?.format === run.format) {
      pending.words += run.words;
      continue;
    }
    flush();
    if (run) pending = run;
    else parts.push(print(child));
  }
  flush();
  return parts.join('');
}

function print(element: Element): string {
  return `<${elementKey(element)} ${attributesOf(element)}>${children(element)}</>`;
}

/**
 * The paragraphs of a main part (`word/document.xml`), each by its identity: a paragraph
 * without one cannot be followed from a version to the next and is left out.
 *
 * @throws Error `writing_version_unreadable` when the part is not well-formed XML.
 */
export function printParagraphs(xml: string): PackagePrints {
  const document = new DOMParser().parseFromString(xml, 'application/xml');
  if (document.getElementsByTagName('parsererror').length > 0)
    throw new Error('writing_version_unreadable');
  const body = document.getElementsByTagNameNS(WORD, 'body')[0];
  const order: string[] = [];
  const prints = new Map<string, string>();
  if (!body) return { order, prints, layout: null };
  for (const paragraph of Array.from(body.getElementsByTagNameNS(WORD, 'p'))) {
    const identity = paragraph.getAttributeNS(WORD_2010, 'paraId')?.toUpperCase();
    if (!identity || prints.has(identity)) continue;
    order.push(identity);
    prints.set(identity, print(paragraph));
  }
  const pages = Array.from(body.children).findLast(
    child => child.namespaceURI === WORD && child.localName === 'sectPr'
  );
  return { order, prints, layout: pages ? print(pages) : null };
}

/** What a version's package tells of it: its paragraphs, and its styles exactly as stored. */
export interface VersionPackage {
  prints: PackagePrints;
  /** The styles part as stored (the editor keeps it byte for byte when nothing in it changes). */
  styles: Uint8Array<ArrayBuffer> | null;
}

/**
 * Read a retained package for its comparison.
 *
 * @throws Error `writing_version_unreadable` when its main part cannot be read.
 */
export async function readVersionPackage(base64: string): Promise<VersionPackage> {
  const bytes = packageBytes(base64);
  const [main, styles] = await Promise.all([
    readPackagePart(bytes, MAIN_PART),
    readPackagePart(bytes, STYLES_PART),
  ]);
  if (!main) throw new Error('writing_version_unreadable');
  return { prints: printParagraphs(new TextDecoder().decode(main)), styles };
}

function sameBytes(
  a: Uint8Array<ArrayBuffer> | null,
  b: Uint8Array<ArrayBuffer> | null
): boolean {
  if (a === null || b === null) return a === b;
  return a.length === b.length && a.every((byte, index) => byte === b[index]);
}

/** What the saved version changed since the version before it, in the saved version's order. */
export function outlineVersion(before: VersionPackage, saved: VersionPackage): VersionOutline {
  const marked: OutlinedParagraph[] = [];
  for (const id of saved.prints.order) {
    const former = before.prints.prints.get(id);
    if (former === undefined) marked.push({ id, added: true });
    else if (former !== saved.prints.prints.get(id)) marked.push({ id, added: false });
  }
  const removed = before.prints.order.filter(id => !saved.prints.prints.has(id));
  return {
    marked,
    removed: removed.length,
    layout: before.prints.layout !== saved.prints.layout,
    styles: !sameBytes(before.styles, saved.styles),
  };
}

/** What the saved version changed since the version before it, read from both packages. */
export async function outlinePackages(before: string, saved: string): Promise<VersionOutline> {
  const [former, current] = await Promise.all([
    readVersionPackage(before),
    readVersionPackage(saved),
  ]);
  return outlineVersion(former, current);
}

/** A paragraph was changed, added or removed: what the engine can mark as revisions. */
export function paragraphsChanged(outline: VersionOutline): boolean {
  return outline.marked.length > 0 || outline.removed > 0;
}
