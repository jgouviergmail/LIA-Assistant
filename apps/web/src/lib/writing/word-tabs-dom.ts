import type { NativeParagraph, NativeTabStop } from '@/types/writing';

/** Native tab glyphs stay in the DOM so display leaders never change UTF-16 coordinates. */
function tabSegments(line: HTMLElement, hiddenPrefix: number, start: number) {
  let offset = start;
  const segments: HTMLElement[] = [];
  const separators: HTMLElement[] = [];
  let segment = line.ownerDocument.createElement('span');
  for (const node of [...line.children]) {
    const length = node.textContent?.length ?? 0;
    if (offset < hiddenPrefix) {
      (node as HTMLElement).hidden = true;
      line.append(node);
    } else if (node.textContent === '\t') {
      segments.push(segment);
      separators.push(node as HTMLElement);
      segment = line.ownerDocument.createElement('span');
    } else segment.append(node);
    offset += length;
  }
  segments.push(segment);
  return { segments, separators };
}

function paintLeader(tab: HTMLElement, stop: NativeTabStop) {
  tab.style.flex = '1 1 0';
  tab.style.minWidth = '0.5rem';
  tab.dataset.wordLeader = stop.leader;
  if (stop.leader === 'none') return;
  const kinds = {
    dot: 'dotted',
    middleDot: 'dotted',
    hyphen: 'dashed',
    underscore: 'solid',
    heavy: 'solid',
  } as const;
  tab.style.borderBottom = `${stop.leader === 'heavy' ? 2 : 1}px ${kinds[stop.leader]} currentColor`;
}

function alignSegments(
  line: HTMLElement,
  segments: HTMLElement[],
  separators: HTMLElement[],
  stops: NativeTabStop[],
  indent: number
) {
  let previous = indent;
  for (let index = 0; index < segments.length; index++) {
    const part = segments[index];
    part.style.minWidth = '0';
    line.append(part);
    const tab = separators[index];
    if (!tab) {
      part.style.flexShrink = '0';
      part.style.whiteSpace = 'nowrap';
      continue;
    }
    tab.dataset.wordTab = String(index);
    Object.assign(tab.style, { fontSize: '0', height: '0', overflow: 'hidden', whiteSpace: 'pre' });
    const stop = stops[index];
    if (index === separators.length - 1) {
      paintLeader(tab, stop);
      part.style.flexShrink = '1';
    } else {
      const width = Math.max(0, (stop?.position_pt ?? previous) - previous);
      part.style.flex = `0 0 ${width}pt`;
      tab.style.flex = '0 0 0';
      previous = stop?.position_pt ?? previous;
    }
    line.append(tab);
  }
}

export function paintWordTabs(
  line: HTMLElement,
  native: NativeParagraph | undefined,
  start: number
) {
  if (!native || (!native.tabs?.length && !native.hidden_prefix)) return;
  const { segments, separators } = tabSegments(line, native.hidden_prefix ?? 0, start);
  if (!separators.length) {
    line.append(...segments);
    return;
  }
  const stops = native.tabs ?? [];
  const last = stops[separators.length - 1];
  if (last?.alignment !== 'right') {
    for (let index = 0; index < segments.length; index++) {
      line.append(segments[index]);
      if (separators[index]) line.append(separators[index]);
    }
    return;
  }
  Object.assign(line.style, {
    display: 'flex',
    alignItems: 'baseline',
    width: '100%',
    minWidth: '0',
    maxWidth: `${Math.max(0, last.position_pt - (native.indent_pt ?? 0))}pt`,
  });
  alignSegments(line, segments, separators, stops, native.indent_pt ?? 0);
}
