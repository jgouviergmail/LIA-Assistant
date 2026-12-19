import { describe, expect, it } from 'vitest';
import { writingNativeFixture } from '../../../../e2e/fixtures/writing-native';
import {
  outlinePackages,
  outlineVersion,
  packageBytes,
  paragraphsChanged,
  printParagraphs,
  readPackagePart,
  type VersionPackage,
} from '../version-outline';

const NAMESPACES =
  'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' +
  'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" ' +
  'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"';

/** A main part holding these paragraphs, then the page setup. */
function main(paragraphs: string, pages = '<w:pgSz w:w="11906" w:h="16838"/>') {
  return `<?xml version="1.0" encoding="UTF-8"?><w:document ${NAMESPACES}><w:body>${paragraphs}<w:sectPr>${pages}</w:sectPr></w:body></w:document>`;
}

function version(xml: string, styles: string | null = '<w:styles/>'): VersionPackage {
  return {
    prints: printParagraphs(xml),
    styles: styles === null ? null : new TextEncoder().encode(styles),
  };
}

function compare(before: string, after: string) {
  return outlineVersion(version(main(before)), version(main(after)));
}

const ONE = '<w:p w14:paraId="00000001"><w:r><w:t>Hello world</w:t></w:r></w:p>';
const TWO = '<w:p w14:paraId="00000002"><w:r><w:t>Second</w:t></w:r></w:p>';

describe('reading what a version changed from its paragraphs', () => {
  it('tells nothing apart for what an exporter rewrites without changing what is read', () => {
    const rewritten =
      '<w:p w14:paraId="00000001" w14:textId="77AA11BB" w:rsidR="00A1" w:rsidRDefault="00B2">' +
      '<w:proofErr w:type="spellStart"/>' +
      '<w:r w:rsidRPr="00C3"><w:t xml:space="preserve">Hello </w:t></w:r>' +
      '<w:r><w:lastRenderedPageBreak/><w:t>world</w:t></w:r>' +
      '<w:proofErr w:type="spellEnd"/>' +
      '</w:p>';

    const outline = compare(ONE + TWO, rewritten + TWO);

    expect(outline).toEqual({ marked: [], removed: 0, layout: false, styles: false });
    expect(paragraphsChanged(outline)).toBe(false);
  });

  it('reads attributes in any order, and renumbered bookmarks and drawings as the same', () => {
    const before =
      '<w:p w14:paraId="00000001"><w:pPr><w:spacing w:before="0" w:after="12"/></w:pPr>' +
      '<w:bookmarkStart w:id="3" w:name="intro"/><w:r><w:t>Hi</w:t></w:r><w:bookmarkEnd w:id="3"/>' +
      '<w:r><w:drawing><wp:inline><wp:docPr id="7" name="Picture 1"/></wp:inline></w:drawing></w:r></w:p>';
    const after =
      '<w:p w14:paraId="00000001"><w:pPr><w:spacing w:after="12" w:before="0"/></w:pPr>' +
      '<w:bookmarkStart w:name="intro" w:id="9"/><w:r><w:t>Hi</w:t></w:r><w:bookmarkEnd w:id="9"/>' +
      '<w:r><w:drawing><wp:inline><wp:docPr name="Picture 1" id="12"/></wp:inline></w:drawing></w:r></w:p>';

    expect(compare(before, after).marked).toEqual([]);
  });

  it.each([
    ['words', '<w:p w14:paraId="00000001"><w:r><w:t>Hello there</w:t></w:r></w:p>'],
    [
      'formatting of the words',
      '<w:p w14:paraId="00000001"><w:r><w:rPr><w:b/></w:rPr><w:t>Hello</w:t></w:r><w:r><w:t> world</w:t></w:r></w:p>',
    ],
    [
      'a heading',
      '<w:p w14:paraId="00000001"><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Hello world</w:t></w:r></w:p>',
    ],
    [
      'a list',
      '<w:p w14:paraId="00000001"><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Hello world</w:t></w:r></w:p>',
    ],
    [
      'a link',
      '<w:p w14:paraId="00000001"><w:hyperlink r:id="rId9" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:r><w:t>Hello</w:t></w:r></w:hyperlink><w:r><w:t> world</w:t></w:r></w:p>',
    ],
    [
      'a picture',
      '<w:p w14:paraId="00000001"><w:r><w:drawing><wp:inline><wp:docPr id="1" name="Picture"/></wp:inline></w:drawing></w:r><w:r><w:t>Hello world</w:t></w:r></w:p>',
    ],
  ])('marks a paragraph whose %s changed', (_, changed) => {
    expect(compare(ONE + TWO, changed + TWO).marked).toEqual([{ id: '00000001', added: false }]);
  });

  it('lists the changed and the added paragraphs in the order they stand, and counts the removed', () => {
    const added = '<w:p w14:paraId="0000000A"><w:r><w:t>New</w:t></w:r></w:p>';
    const third = '<w:p w14:paraId="00000003"><w:r><w:t>Third</w:t></w:r></w:p>';
    const changed = '<w:p w14:paraId="00000003"><w:r><w:t>Third, edited</w:t></w:r></w:p>';

    const outline = compare(ONE + TWO + third, added + changed + ONE);

    expect(outline.marked).toEqual([
      { id: '0000000A', added: true },
      { id: '00000003', added: false },
    ]);
    expect(outline.removed).toBe(1);
    expect(paragraphsChanged(outline)).toBe(true);
  });

  it('follows the paragraphs of a table cell, and leaves out a paragraph without identity', () => {
    const table = (words: string) =>
      `<w:tbl><w:tr><w:tc><w:p w14:paraId="0000000C"><w:r><w:t>${words}</w:t></w:r></w:p></w:tc></w:tr></w:tbl>`;
    const anonymous = '<w:p><w:r><w:t>Nobody</w:t></w:r></w:p>';

    const outline = compare(ONE + table('Cell'), ONE + anonymous + table('Cell edited'));

    expect(outline.marked).toEqual([{ id: '0000000C', added: false }]);
    expect(outline.removed).toBe(0);
  });

  it('tells pages set out anew and styles that changed, apart from the paragraphs', () => {
    const portrait = version(main(ONE));
    const landscape = version(
      main(ONE, '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'),
      '<w:styles><w:style w:styleId="Hyperlink"/></w:styles>'
    );

    const outline = outlineVersion(portrait, landscape);

    expect(outline).toEqual({ marked: [], removed: 0, layout: true, styles: true });
    expect(paragraphsChanged(outline)).toBe(false);
  });

  it('refuses a part that is not well-formed', () => {
    expect(() => printParagraphs('<w:document><w:body>')).toThrow('writing_version_unreadable');
  });
});

/** A zip archive whose parts are stored as they are (method 0, no compression). */
function storedZip(parts: Record<string, string>): Uint8Array<ArrayBuffer> {
  const encoder = new TextEncoder();
  const locals: number[] = [];
  const central: number[] = [];
  const u16 = (value: number) => [value & 0xff, (value >>> 8) & 0xff];
  const u32 = (value: number) => [...u16(value & 0xffff), ...u16(value >>> 16)];
  let count = 0;
  for (const [name, text] of Object.entries(parts)) {
    const nameBytes = [...encoder.encode(name)];
    const data = [...encoder.encode(text)];
    const offset = locals.length;
    // CRC-32 is not read: the reader trusts the sizes the directory states.
    locals.push(...u32(0x04034b50), ...u16(20), ...u16(0), ...u16(0), ...u32(0), ...u32(0));
    locals.push(...u32(data.length), ...u32(data.length), ...u16(nameBytes.length), ...u16(0));
    locals.push(...nameBytes, ...data);
    central.push(...u32(0x02014b50), ...u16(20), ...u16(20), ...u16(0), ...u16(0), ...u32(0));
    central.push(...u32(0), ...u32(data.length), ...u32(data.length), ...u16(nameBytes.length));
    central.push(...u16(0), ...u16(0), ...u16(0), ...u16(0), ...u32(0), ...u32(offset));
    central.push(...nameBytes);
    count++;
  }
  const end = [
    ...u32(0x06054b50),
    ...u16(0),
    ...u16(0),
    ...u16(count),
    ...u16(count),
    ...u32(central.length),
    ...u32(locals.length),
    ...u16(0),
  ];
  return new Uint8Array([...locals, ...central, ...end]);
}

function base64Of(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes));
}

describe('reading the parts of a package', () => {
  it('reads a stored part, and none that the archive does not hold', async () => {
    const zip = storedZip({ 'word/document.xml': '<doc/>', 'word/styles.xml': '<styles/>' });

    const part = await readPackagePart(zip, 'word/styles.xml');

    expect(part && new TextDecoder().decode(part)).toBe('<styles/>');
    await expect(readPackagePart(zip, 'word/numbering.xml')).resolves.toBeNull();
    await expect(
      readPackagePart(new Uint8Array([1, 2, 3]), 'word/document.xml')
    ).resolves.toBeNull();
  });

  it('reads the compressed main part of a real Word package', async () => {
    const bytes = packageBytes(writingNativeFixture.native_editor.file_base64);

    const part = await readPackagePart(bytes, 'word/document.xml');
    const read = printParagraphs(new TextDecoder().decode(part ?? new Uint8Array()));

    expect(read.order.length).toBeGreaterThan(40);
    expect(read.layout).not.toBeNull();
  });

  it('tells nothing apart between a package and itself', async () => {
    const package_ = writingNativeFixture.native_editor.file_base64;

    await expect(outlinePackages(package_, package_)).resolves.toEqual({
      marked: [],
      removed: 0,
      layout: false,
      styles: false,
    });
  });

  it('compares two packages paragraph by paragraph', async () => {
    const before = storedZip({ 'word/document.xml': main(ONE + TWO) });
    const after = storedZip({
      'word/document.xml': main(ONE.replace('Hello', 'Goodbye') + TWO),
      'word/styles.xml': '<w:styles/>',
    });

    const outline = await outlinePackages(base64Of(before), base64Of(after));

    expect(outline).toEqual({
      marked: [{ id: '00000001', added: false }],
      removed: 0,
      layout: false,
      // A styles part the version before did not hold is a change of its styles.
      styles: true,
    });
  });

  it('refuses a package without a main part', async () => {
    const zip = storedZip({ 'word/styles.xml': '<styles/>' });

    await expect(outlinePackages(base64Of(zip), base64Of(zip))).rejects.toThrow(
      'writing_version_unreadable'
    );
  });
});
