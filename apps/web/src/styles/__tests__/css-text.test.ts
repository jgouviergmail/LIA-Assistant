/**
 * The style guards read a stylesheet's text with its comments taken out. A glob in a
 * string holds `/*` (`@source not '../model/{a,b}/**';`, 2026-12-21): read as a comment's
 * start, it swallowed every rule up to the next comment's end, and the chat layout guard
 * found none of the rules it pins.
 */
import { describe, expect, it } from 'vitest';

import { withoutComments } from './css-text';

describe('withoutComments', () => {
  it('keeps the rules after a glob that holds a comment opener', () => {
    const css = [
      "@source not '../components/eyes/model/{theatre,shaders}/**';",
      '/* A note. */',
      '.bubble { max-width: 100%; }',
    ].join('\n');
    const text = withoutComments(css);
    expect(text).toContain("'../components/eyes/model/{theatre,shaders}/**'");
    expect(text).toContain('.bubble { max-width: 100%; }');
    expect(text).not.toContain('A note.');
  });

  it('opens no string on an apostrophe inside a comment', () => {
    const css = "/* The companions' engine. */\n.a { color: red; }\n/* b */\n.c { top: 0; }";
    expect(withoutComments(css)).toBe('\n.a { color: red; }\n\n.c { top: 0; }');
  });

  it('keeps the line breaks of a comment when asked, so that lines keep their numbers', () => {
    const css = '/* one\n two */\n.a { top: 0; }';
    const text = withoutComments(css, true);
    expect(text.split('\n')).toHaveLength(3);
    expect(text.split('\n')[2]).toBe('.a { top: 0; }');
    expect(text).not.toContain('one');
  });
});
