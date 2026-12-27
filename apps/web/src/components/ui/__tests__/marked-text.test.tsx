/**
 * Text with what a search found marked — on the ORIGINAL characters, as React
 * children, never as markup built from what the person typed.
 *
 * Two readings: the one string a list filtered in the page reads (the feed, the
 * settings), and every word wherever it stands, for a search the server reads word
 * by word (what was said and remembered, ADR-417).
 */
import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { MarkedRanges, MarkedText } from '../marked-text';

function marked(container: HTMLElement): Array<string | null> {
  return Array.from(container.querySelectorAll('mark'), mark => mark.textContent);
}

describe('MarkedText — the search as one string', () => {
  it('marks the string where it stands, on the characters of the text', () => {
    const { container } = render(<MarkedText text="Le Thème sombre, thème clair" query="theme" />);
    expect(marked(container)).toEqual(['Thème', 'thème']);
    expect(container).toHaveTextContent('Le Thème sombre, thème clair');
  });

  it('does not read the words apart', () => {
    const { container } = render(
      <MarkedText text="Le devis de la toiture" query="toiture devis" />
    );
    expect(marked(container)).toEqual([]);
  });

  it('marks nothing for a blank search, and never turns what was typed into markup', () => {
    const blank = render(<MarkedText text="Le devis" query="   " />);
    expect(marked(blank.container)).toEqual([]);

    const typed = render(<MarkedText text="un <b>devis</b>" query="<b>" />);
    expect(marked(typed.container)).toEqual(['<b>']);
    expect(typed.container.querySelector('b')).toBeNull();
  });
});

describe('MarkedText — every word of the search', () => {
  it('marks each word wherever it stands, in the order of the text', () => {
    const { container } = render(
      <MarkedText text="Le devis de la TOITURE" query="toiture - dévis" everyWord />
    );
    expect(marked(container)).toEqual(['devis', 'TOITURE']);
    expect(container).toHaveTextContent('Le devis de la TOITURE');
  });

  it('marks the words a text holds, whatever the others', () => {
    const { container } = render(
      <MarkedText text="La toiture fuit" query="devis toiture" everyWord />
    );
    expect(marked(container)).toEqual(['toiture']);
  });

  it('marks nothing for a blank search', () => {
    const { container } = render(<MarkedText text="Le devis" query=" " everyWord />);
    expect(marked(container)).toEqual([]);
  });
});

describe('MarkedRanges', () => {
  it('marks the parts it is given and draws them as the surface asks', () => {
    const { container } = render(
      <MarkedRanges
        text="Le devis arrive"
        ranges={[
          { start: 3, end: 8 },
          { start: 9, end: 15 },
        ]}
        markClassName="lia-search-mark"
      />
    );
    expect(marked(container)).toEqual(['devis', 'arrive']);
    expect(container.querySelectorAll('mark.lia-search-mark')).toHaveLength(2);
    expect(container).toHaveTextContent('Le devis arrive');
  });

  it('shows the text as it is when nothing is to mark', () => {
    const { container } = render(<MarkedRanges text="Le devis" ranges={[]} />);
    expect(container.textContent).toBe('Le devis');
    expect(marked(container)).toEqual([]);
  });
});
