/**
 * buildSearchExcerpt — plain-text excerpt around the first match (QW-2).
 */
import { describe, expect, it } from 'vitest';

import {
  buildSearchExcerpt,
  plainTextLines,
  plainTextPiece,
  searchPlainText,
  type SearchExcerpt,
} from '../search-excerpt';

/** The words an excerpt marks, as the reader sees them. */
function marked(excerpt: SearchExcerpt | null): string[] {
  if (excerpt === null) return [];
  return excerpt.marks.map(({ start, end }) => excerpt.text.slice(start, end));
}

describe('buildSearchExcerpt', () => {
  it('returns the match with its surrounding window', () => {
    const excerpt = buildSearchExcerpt('Bonjour, la réunion de demain est confirmée.', 'reunion');

    expect(excerpt).toEqual({
      text: 'Bonjour, la réunion de demain est confirmée.',
      marks: [{ start: 12, end: 19 }],
    });
  });

  it('elides long sides with ellipses', () => {
    const long = `${'a'.repeat(100)} pizza ${'b'.repeat(100)}`;

    const excerpt = buildSearchExcerpt(long, 'pizza', 10);

    expect(excerpt?.text).toBe(`…${'a'.repeat(9)} pizza ${'b'.repeat(9)}…`);
    expect(marked(excerpt)).toEqual(['pizza']);
  });

  it('opens on the first word found and marks every word the window holds', () => {
    // The words of a search are rarely side by side (ADR-417): each is marked where
    // the window shows it, and the window opens on the first one the message holds.
    const content = `${'début '.repeat(40)}le devis de la toiture ${'milieu '.repeat(40)}la toiture encore`;

    const excerpt = buildSearchExcerpt(content, 'toiture, devis', 20);

    expect(marked(excerpt)).toEqual(['devis', 'toiture']);
    expect(excerpt?.text.startsWith('…')).toBe(true);
    expect(excerpt?.text.endsWith('…')).toBe(true);
  });

  it('strips HTML before matching (assistant bubbles are HTML)', () => {
    const excerpt = buildSearchExcerpt(
      '<div class="lia-response"><p>Ta <strong>pizza</strong> arrive.</p></div>',
      'pizza'
    );

    expect(marked(excerpt)).toEqual(['pizza']);
    expect(excerpt?.text).toContain('Ta ');
    expect(excerpt?.text).not.toContain('<');
  });

  it('returns null when the term only matched markup', () => {
    const excerpt = buildSearchExcerpt('<div data-x="pizza">rien ici</div>', 'pizza');

    expect(excerpt).toBeNull();
  });

  it('returns null for empty queries or no match', () => {
    expect(buildSearchExcerpt('contenu', '  ')).toBeNull();
    expect(buildSearchExcerpt('contenu', 'absent')).toBeNull();
  });

  it('shows the words of a Markdown answer, not its marks', () => {
    // What the exchange history keeps of an answer is Markdown (ADR-417).
    const excerpt = buildSearchExcerpt(
      '## The quote\n\nYes: the **Copper Lanterns** quote arrived, see `quote.pdf`.',
      'copper lanterns'
    );

    expect(excerpt?.text).toBe('The quote Yes: the Copper Lanterns quote arrived, see quote.pdf.');
    expect(marked(excerpt)).toEqual(['Copper', 'Lanterns']);
  });

  it('leaves a hash and a star that are no marks where they were typed', () => {
    const excerpt = buildSearchExcerpt('Ticket #42: 3 * 4 is twelve, said the pizza man', 'pizza');

    expect(excerpt?.text).toBe('Ticket #42: 3 * 4 is twelve, said the pizza man');
    expect(marked(excerpt)).toEqual(['pizza']);
  });
});

describe('searchPlainText', () => {
  it('is the one-line text a result falls back on when its match cannot be shown', () => {
    expect(
      searchPlainText('<div class="lia-response"><h2>Title</h2><p>Some **words**</p></div>')
    ).toBe('Title Some words');
  });

  it('reads a link, and an image, as the words it shows', () => {
    expect(
      searchPlainText(
        'Write to [the supplier](mailto:quotes@example.test), see ![the plan](https://example.test/p.png).'
      )
    ).toBe('Write to the supplier, see the plan.');
  });

  it('leaves brackets that are no link where they were typed', () => {
    const typed = 'An option [beta] (not yet on), a list [1], an index a[0](x y)';

    expect(searchPlainText(typed)).toBe(typed);
  });
});

describe('plainTextLines', () => {
  it('keeps the lines of a message read whole, without its marks', () => {
    const answer =
      '## The quote\n\nIt covers:\n- twelve **lanterns**\n- the `wiring`\n\n\n\nValid thirty days.';

    expect(plainTextLines(answer)).toBe(
      'The quote\n\nIt covers:\n- twelve lanterns\n- the wiring\n\nValid thirty days.'
    );
  });

  it('reads the blanks around a line break as that break alone', () => {
    expect(plainTextLines('one  \t \n   two')).toBe('one\ntwo');
  });

  it('reads a link as the words it shows', () => {
    expect(plainTextLines('See [the quote](https://example.test/q).\nThen answer.')).toBe(
      'See the quote.\nThen answer.'
    );
  });
});

describe('plainTextPiece', () => {
  const whole = { before: false, after: false };

  it('reads a paragraph or a list item a line, without a blank one', () => {
    const answer =
      '## The quote\n\nIt covers,\nin one visit:\n- twelve **lanterns**\n  1. hung\n' +
      '* the wiring\n\n\nValid thirty days.';

    // A paragraph folded on two lines reads as one; each item of a list keeps its own.
    expect(plainTextPiece(answer, whole)).toBe(
      'The quote\nIt covers, in one visit:\n- twelve lanterns\n1. hung\n* the wiring\n' +
        'Valid thirty days.'
    );
  });

  it('reads a card kept as Markdown without a line a word', () => {
    // The shape the history keeps of a card: titles, then each label on a line of its
    // own above its value (a definition list), the value marked and sometimes a link.
    const card =
      'Contact card\n\n## Identity\n\nName\n:   **Camille Durand**\n\nIdentifier\n' +
      ':   `people/c-01`\n\n## Contact\n\nE-mail\n' +
      ':   [camille@example.test](mailto:camille@example.test)';

    expect(plainTextPiece(card, whole)).toBe(
      'Contact card\nIdentity\nName : Camille Durand\nIdentifier : people/c-01\n' +
        'Contact\nE-mail : camille@example.test'
    );
    // Cut inside the address, as a window of the list cuts it.
    expect(plainTextPiece('E-mail\n:   [camille@example.t', { before: false, after: true })).toBe(
      'E-mail : camille@example.t'
    );
  });

  it('reads a link the piece was cut inside as the words that are left of it', () => {
    const after = { before: false, after: true };

    // Cut inside the target, then inside the label: a long address is where a cut falls.
    expect(plainTextPiece('The plan: [the drawing](https://example.test/pla', after)).toBe(
      'The plan: the drawing'
    );
    expect(plainTextPiece('The plan: [the dra', after)).toBe('The plan: the dra');
    // The same text, whole: the brackets were typed, and stay.
    expect(plainTextPiece('The plan: [the dra', whole)).toBe('The plan: [the dra');
  });

  it('reads a link the piece starts inside as the words that are left of it', () => {
    const before = { before: true, after: false };

    expect(plainTextPiece('rawing](https://example.test/plan) is attached.', before)).toBe(
      'rawing is attached.'
    );
    // What follows the bracket is no address (it holds a blank): typed text, left as typed.
    expect(plainTextPiece('item](x y) stays', before)).toBe('item](x y) stays');
  });
});
