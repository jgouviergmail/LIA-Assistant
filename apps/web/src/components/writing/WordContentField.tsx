'use client';

import { useCallback, useContext, useLayoutEffect, useMemo, useRef, type RefObject } from 'react';
import type { NativeParagraph, NativeWordPresentation, WordBlock } from '@/types/writing';
import { NativeWordLayout } from './NativeWordLayout';
import { listOffsets } from '@/lib/writing/word-paragraphs';
import { paintWordContent } from '@/lib/writing/word-paint';
import { passageEditable, withWordText, type WordPassage } from '@/lib/writing/word-flow';
import { readPassage, selectPassage } from '@/lib/writing/word-flow-dom';
import { buildWordStructure, syncWordStructure, wordRows } from '@/lib/writing/word-structure-dom';
import { WordInsertionContext } from './WordInsertionContext';
import { nativeSelection } from '@/lib/writing/word-flow';

function paintParagraph(
  row: HTMLElement,
  block: WordBlock,
  listOffset: number,
  native?: NativeParagraph,
  pictureLabels?: NativeWordPresentation['pictureLabels']
) {
  row.dataset.wordId = String(block.id);
  row.className = '';
  if (block.editable) row.removeAttribute('contenteditable');
  else {
    row.contentEditable = 'false';
    if (!native) row.classList.add('text-muted-foreground');
  }
  paintWordContent(row, block, listOffset, native, pictureLabels);
  if (!row.firstChild) row.append(row.ownerDocument.createElement('br'));
}

function inputText(event: InputEvent): string | null {
  if (event.inputType === 'insertParagraph' || event.inputType === 'insertLineBreak') return '\n';
  if (event.inputType === 'insertText' && !event.isComposing) return event.data;
  return null;
}

interface Props {
  field: RefObject<HTMLDivElement | null>;
  blocks: readonly WordBlock[];
  label: string;
  readOnly: boolean;
  takeRestoredSelection: () => WordPassage | null;
  onSelect: (range: WordPassage) => void;
  onInput: (blocks: WordBlock[], range: WordPassage) => void;
  onInsert: (range: WordPassage, text: string, typing?: boolean) => void;
  onShortcut: (key: string, shift: boolean, range: WordPassage) => boolean;
}

function structureChanged(
  force: boolean,
  layoutChanged: boolean,
  rows: HTMLElement[],
  blocks: readonly WordBlock[],
  element: HTMLElement
) {
  return force || layoutChanged || rows.length !== blocks.length || !element.firstChild;
}

function focusInserted(
  element: HTMLElement,
  blocks: readonly WordBlock[],
  id: number | null | undefined
) {
  if (id == null) return false;
  const index = blocks.findIndex(block => block.id === id);
  if (index < 0) return false;
  element.focus({ preventScroll: true });
  selectPassage(element, { first: { index, offset: 0 }, last: { index, offset: 0 } });
  return true;
}

function paintChangedRows(
  rows: HTMLElement[],
  blocks: readonly WordBlock[],
  offsets: number[],
  previous: { blocks: readonly WordBlock[]; offsets: number[] },
  options: {
    redraw: boolean;
    layout: NativeWordPresentation | undefined;
  }
) {
  for (const [index, block] of blocks.entries()) {
    const row = rows[index];
    if (
      options.redraw ||
      row.dataset.wordId !== String(block.id) ||
      previous.blocks[index] !== block ||
      previous.offsets[index] !== offsets[index]
    ) {
      paintParagraph(
        row,
        block,
        offsets[index],
        options.layout?.paragraphs[block.id],
        options.layout?.pictureLabels
      );
    }
  }
}

/** One browser editing host. Native Word identities live on its paragraph nodes. */
export function WordContentField({
  field,
  blocks,
  label,
  readOnly,
  takeRestoredSelection,
  onSelect,
  onInput,
  onInsert,
  onShortcut,
}: Props) {
  const composing = useRef(false);
  const painted = useRef<readonly WordBlock[]>([]);
  const listStarts = useMemo(() => listOffsets(blocks), [blocks]);
  const layout = useContext(NativeWordLayout);
  const insertions = useContext(WordInsertionContext);
  const rows = useRef<HTMLElement[]>([]);
  const previousLayout = useRef(layout);
  const previousOffsets = useRef<number[]>([]);
  const repaint = useCallback(
    (element: HTMLElement, force = false) => {
      const wanted = takeRestoredSelection() ?? readPassage(element);
      const redraw = force || previousLayout.current !== layout;
      if (
        structureChanged(force, previousLayout.current !== layout, rows.current, blocks, element)
      ) {
        rows.current = buildWordStructure(element, blocks, layout?.structure);
      }
      paintChangedRows(
        rows.current,
        blocks,
        listStarts,
        { blocks: painted.current, offsets: previousOffsets.current },
        { redraw, layout }
      );
      syncWordStructure(element);
      previousLayout.current = layout;
      previousOffsets.current = listStarts;
      painted.current = blocks;
      if (focusInserted(element, blocks, insertions?.takeFocus())) return;
      if (wanted && element === element.ownerDocument.activeElement) selectPassage(element, wanted);
    },
    [blocks, listStarts, takeRestoredSelection, layout, insertions]
  );

  useLayoutEffect(() => {
    if (field.current && !composing.current) repaint(field.current);
  }, [field, repaint]);

  const capture = () => {
    const range = field.current && readPassage(field.current);
    if (range) onSelect(range);
  };
  useLayoutEffect(() => {
    const doc = field.current?.ownerDocument;
    const captureSelection = () => {
      if (field.current === doc?.activeElement) capture();
    };
    doc?.addEventListener('selectionchange', captureSelection);
    return () => doc?.removeEventListener('selectionchange', captureSelection);
  });

  useLayoutEffect(() => {
    const element = field.current;
    if (!element) return;
    const before = (event: InputEvent) => {
      const range = readPassage(element, event.getTargetRanges?.()[0]) ?? readPassage(element);
      if (!range) return;
      if (readOnly || !passageEditable(blocks, range)) {
        event.preventDefault();
        return;
      }
      if (event.inputType === 'historyUndo' || event.inputType === 'historyRedo') {
        event.preventDefault();
        onShortcut(event.inputType === 'historyUndo' ? 'z' : 'y', false, range);
        return;
      }
      const text = inputText(event);
      if (text !== null) {
        event.preventDefault();
        onInsert(range, text, event.inputType === 'insertText');
        return;
      }
      if (range.first.index === range.last.index) return;
      event.preventDefault();
      if (event.inputType.startsWith('delete')) onInsert(range, '');
      else if (event.data !== null) onInsert(range, event.data);
    };
    element.addEventListener('beforeinput', before);
    return () => element.removeEventListener('beforeinput', before);
  });

  const changed = () => {
    const element = field.current;
    if (!element || readOnly || composing.current) return;
    const range = readPassage(element);
    const paragraphs = wordRows(element);
    if (!range || paragraphs.length !== blocks.length || !passageEditable(blocks, range)) {
      element.replaceChildren();
      repaint(element, true);
      return;
    }
    const index = range.last.index;
    const row = paragraphs[index];
    const next = blocks.slice();
    next[index] = withWordText(blocks[index], row.textContent ?? '');
    onInput(next, range);
    onSelect(range);
  };
  return (
    <div
      ref={field}
      role="textbox"
      aria-label={label}
      aria-multiline="true"
      aria-readonly={readOnly}
      contentEditable={readOnly ? false : 'plaintext-only'}
      suppressContentEditableWarning
      tabIndex={0}
      dir="auto"
      data-word-paper={layout?.paragraphs.length || layout?.structure?.length ? true : undefined}
      className="min-h-[54svh] min-w-0 whitespace-pre-wrap break-words rounded-lg border bg-background px-3 py-3 text-base leading-relaxed sm:px-5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring data-[word-paper]:bg-white data-[word-paper]:text-black"
      onInput={changed}
      onMouseUp={capture}
      onKeyUp={capture}
      onFocus={capture}
      onCompositionStart={() => {
        composing.current = true;
      }}
      onCompositionEnd={() => {
        composing.current = false;
        changed();
      }}
      onPaste={event => {
        event.preventDefault();
        const range = readPassage(event.currentTarget);
        const image = [...event.clipboardData.files].find(file => file.type.startsWith('image/'));
        if (image && range && insertions) {
          if (!readOnly) insertions.image(image, nativeSelection(blocks, range));
          return;
        }
        if (range && !readOnly) onInsert(range, event.clipboardData.getData('text/plain'));
      }}
      onDrop={event => event.preventDefault()}
      onKeyDown={event => {
        if (readOnly || event.nativeEvent.isComposing) return;
        const range = readPassage(event.currentTarget);
        if (!range) return;
        if (event.key === 'Enter') {
          event.preventDefault();
          onInsert(range, '\n');
          return;
        }
        if (
          (event.ctrlKey || event.metaKey) &&
          onShortcut(event.key.toLowerCase(), event.shiftKey, range)
        )
          event.preventDefault();
      }}
    />
  );
}
