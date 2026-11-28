/** What makes a line break where it breaks: copied from the field to its measuring twin. */
const WRAPPING = [
  'font-family',
  'font-size',
  'font-weight',
  'font-style',
  'font-variant',
  'font-stretch',
  'font-kerning',
  'font-feature-settings',
  'letter-spacing',
  'word-spacing',
  'line-height',
  'text-transform',
  'text-indent',
  'tab-size',
  'direction',
  'padding-top',
  'padding-right',
  'padding-bottom',
  'padding-left',
] as const;

/** Room kept clear of the window's edges and of the bars that stay over the page. */
const EDGE_ROOM_PX = 96;

/**
 * The line a character of a text field stands on, counted from the top of the field's own
 * content: measured on a twin of the field holding the text before that character.
 */
function lineOf(field: HTMLTextAreaElement, offset: number): { top: number; height: number } {
  const owner = field.ownerDocument;
  const style = getComputedStyle(field);
  const twin = owner.createElement('div');
  for (const property of WRAPPING)
    twin.style.setProperty(property, style.getPropertyValue(property));
  Object.assign(twin.style, {
    position: 'absolute',
    visibility: 'hidden',
    top: '0',
    left: '-9999px',
    boxSizing: 'border-box',
    // The field's own width without its scrollbar: lines wrap at the same column.
    width: `${field.clientWidth}px`,
    whiteSpace: 'pre-wrap',
    overflowWrap: 'break-word',
  });
  twin.textContent = field.value.slice(0, offset);
  const mark = owner.createElement('span');
  // A character of no width: it takes its line's height without moving a word.
  mark.textContent = '\u200b';
  twin.append(mark);
  owner.body.append(twin);
  const line = { top: mark.offsetTop, height: mark.offsetHeight };
  twin.remove();
  return line;
}

/**
 * Put the cursor of a text field before a character and bring that character into view: the
 * field turns its own lines so that the line stands in its middle, then the window follows
 * when the line would stay under a bar or outside the screen. The field takes the focus only
 * when asked (a keyboard would open on a touch screen).
 */
export function revealTextareaOffset(
  field: HTMLTextAreaElement,
  offset: number,
  focus: boolean
): void {
  const at = Math.max(0, Math.min(offset, field.value.length));
  if (focus) field.focus({ preventScroll: true });
  field.setSelectionRange(at, at);
  const line = lineOf(field, at);
  field.scrollTop = Math.max(0, line.top - (field.clientHeight - line.height) / 2);
  const view = field.ownerDocument.defaultView;
  if (!view) return;
  const top = field.getBoundingClientRect().top + field.clientTop + line.top - field.scrollTop;
  const header = Number.parseFloat(
    getComputedStyle(field).getPropertyValue('--writing-header-bottom')
  );
  const clear = (Number.isFinite(header) ? header : 0) + EDGE_ROOM_PX;
  if (top >= clear && top + line.height <= view.innerHeight - EDGE_ROOM_PX) return;
  view.scrollBy({ top: top - view.innerHeight / 2, behavior: 'instant' });
}
