/**
 * A stylesheet's text for the style guards: comments out, strings whole.
 *
 * Comments and strings are read in ONE pass, so that neither opens the other: a glob in a
 * string holds `/*` without opening a comment (`@source not '../model/{a,b}/**';`) — a
 * pattern over comments alone swallowed every rule up to the next comment's end on
 * 2026-12-21 — and an apostrophe in a comment opens no string. A CSS string ends on its
 * line.
 */

const COMMENT_OR_STRING = /\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'/g;

/**
 * The stylesheet with its comments taken out and its strings left as written.
 *
 * @param css - The stylesheet's text.
 * @param keepLines - Blank a comment but keep its line breaks, so lines keep their numbers.
 * @returns The text the rules are read from.
 */
export function withoutComments(css: string, keepLines = false): string {
  return css.replace(COMMENT_OR_STRING, token => {
    if (!token.startsWith('/*')) return token;
    return keepLines ? token.replace(/[^\n]/g, ' ') : '';
  });
}
