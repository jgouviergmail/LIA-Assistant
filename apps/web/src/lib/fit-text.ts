/**
 * A text held to a length the server enforces, counted as the server counts it: in letters
 * (code points, as Python's strings do), never in UTF-16 units. A text that fits is kept as it
 * is; a longer one is cut at a word when a word ends late enough to keep it useful, inside the
 * last word otherwise, and the cut is marked by an ellipsis counted within the bound.
 */

const ELLIPSIS = '…';
/** A cut at a word keeps at least this share of the room; an earlier word cuts inside. */
const WORD_CUT_SHARE = 0.6;

/**
 * Hold a text to a bound.
 *
 * @param text - The text, as it will be sent.
 * @param limit - The most letters the server accepts.
 * @returns The text itself when it fits, else its head and an ellipsis, within the bound.
 */
export function fitText(text: string, limit: number): string {
  const letters = Array.from(text);
  if (letters.length <= limit) return text;
  const kept = letters.slice(0, Math.max(0, limit - 1));
  let end = kept.length;
  for (let at = kept.length - 1; at >= Math.ceil(kept.length * WORD_CUT_SHARE); at--) {
    if (/\s/u.test(kept[at])) {
      end = at;
      break;
    }
  }
  return kept.slice(0, end).join('').trimEnd() + ELLIPSIS;
}
