'use client';

import { useCallback, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { formatWordSelection, wordSelectionFormatting } from '@/lib/writing/word-styles';
import { formatWordParagraph, paragraphAt } from '@/lib/writing/word-paragraphs';
import {
  mapPassage,
  nativeSelection,
  passageEditable,
  replacePassage,
  type WordPassage,
} from '@/lib/writing/word-flow';
import { selectPassage } from '@/lib/writing/word-flow-dom';
import type {
  WordBlock,
  WordFormatting,
  WordParagraphFormatting,
  WritingSelection,
} from '@/types/writing';
import { WordContentField } from './WordContentField';
import { WordFormatBar } from './WordFormatBar';
import { WordInsertBar } from './WordInsertBar';
import { WritingToolSlot } from './WritingTools';

interface WordEditState {
  blocks: WordBlock[];
  range: WordPassage;
}
const SHORTCUTS = { b: 'bold', i: 'italic', u: 'underline' } as const;

function selectionStyle(block: WordBlock, range: WordPassage) {
  const end = range.first.index === range.last.index ? range.last.offset : block.text.length;
  return wordSelectionFormatting(block, range.first.offset, end);
}

export function WordParagraphs({
  lng,
  contentHeader,
  blocks,
  readOnly,
  onReplace,
  onSelect,
}: {
  lng: Language;
  contentHeader: ReactNode;
  blocks: WordBlock[];
  readOnly: boolean;
  onReplace: (blocks: WordBlock[]) => void;
  onSelect: (selection: WritingSelection) => void;
}) {
  const { t } = useTranslation(lng);
  const [selection, setSelection] = useState<WordPassage | null>(null);
  const field = useRef<HTMLDivElement>(null);
  const restore = useRef<WordPassage | null>(null);
  const takeRestoredSelection = useCallback(() => {
    const range = restore.current;
    restore.current = null;
    return range;
  }, []);
  const undo = useRef({
    past: [] as WordEditState[],
    future: [] as WordEditState[],
    typing: -1,
    time: 0,
  });
  const current = selection && blocks[selection.first.index];
  const editable = !readOnly && !!selection && passageEditable(blocks, selection);

  const formatting = current && selection ? selectionStyle(current, selection) : {};
  const capture = (range: WordPassage) => {
    if (!blocks[range.first.index] || !blocks[range.last.index]) return;
    const same =
      selection &&
      selection.first.index === range.first.index &&
      selection.first.offset === range.first.offset &&
      selection.last.index === range.last.index &&
      selection.last.offset === range.last.offset;
    if (!same) setSelection(range);
    // Always said: the workspace drops its copy when a proposal is accepted or a version is
    // restored, and the same caret put back must reach it again. It ignores a repeat itself.
    onSelect(nativeSelection(blocks, range));
  };
  const commit = (next: WordBlock[], before: WordPassage, after: WordPassage, typing = false) => {
    if (readOnly || next.every((block, index) => block === blocks[index])) return;
    const history = undo.current;
    if (!typing || history.typing !== before.first.index || Date.now() - history.time > 1000) {
      history.past.push({ blocks, range: before });
      if (history.past.length > 100) history.past.shift();
    }
    history.typing = typing ? before.first.index : -1;
    history.time = Date.now();
    history.future = [];
    restore.current = after;
    onReplace(next);
    setSelection(after);
    onSelect(nativeSelection(next, after));
  };
  const refocus = (range: WordPassage) => {
    if (!field.current) return;
    field.current.focus({ preventScroll: true });
    selectPassage(field.current, range);
    setSelection(range);
    onSelect(nativeSelection(blocks, range));
  };
  const styleRange = (range: WordPassage, style: WordFormatting) => {
    if (!passageEditable(blocks, range) || readOnly) return;
    const next = mapPassage(blocks, range, (block, part) =>
      formatWordSelection(block, part.start, part.end, style)
    );
    commit(next, range, range);
    refocus(range);
  };
  const paragraph = (style: WordParagraphFormatting) => {
    if (!editable || !selection) return;
    const next = mapPassage(blocks, selection, (block, part, index) => {
      const edge = index === selection.first.index || index === selection.last.index;
      if (edge && selection.first.index !== selection.last.index && part.start === part.end)
        return block;
      return formatWordParagraph(block, part, style);
    });
    commit(next, selection, selection);
    refocus(selection);
  };
  const shortcut = (key: string, shift: boolean, range: WordPassage) => {
    if (Object.hasOwn(SHORTCUTS, key)) {
      const style = SHORTCUTS[key as keyof typeof SHORTCUTS];
      styleRange(range, { [style]: !formatting[style] });
      return true;
    }
    if (key !== 'y' && key !== 'z') return false;
    const history = undo.current;
    const redo = key === 'y' || shift;
    const target = (redo ? history.future : history.past).pop();
    if (target) {
      (redo ? history.past : history.future).push({ blocks, range });
      history.typing = -1;
      restore.current = target.range;
      onReplace(target.blocks);
      setSelection(target.range);
      onSelect(nativeSelection(target.blocks, target.range));
    }
    return true;
  };
  const insert = (range: WordPassage, text: string, typing = false) => {
    if (!passageEditable(blocks, range)) return;
    const result = replacePassage(blocks, range, text);
    commit(result.blocks, range, result.selection, typing);
  };
  return (
    <div className="space-y-3">
      <div className="space-y-2 lg:sticky lg:top-[var(--writing-header-bottom,0px)] lg:z-20 lg:rounded-lg lg:bg-card lg:pb-2">
        <WritingToolSlot name="format" lng={lng}>
          <WordFormatBar
            lng={lng}
            disabled={!editable}
            hasSelection={
              !!selection &&
              (selection.first.index !== selection.last.index ||
                selection.first.offset !== selection.last.offset)
            }
            formatting={formatting}
            paragraph={
              current && selection
                ? paragraphAt(current, selection.first.offset).formatting
                : undefined
            }
            onFormat={style => selection && styleRange(selection, style)}
            onParagraph={paragraph}
            tools={
              <WordInsertBar
                lng={lng}
                selection={selection ? nativeSelection(blocks, selection) : null}
              />
            }
          />
        </WritingToolSlot>
      </div>
      {contentHeader}
      <WordContentField
        field={field}
        blocks={blocks}
        label={t('writing.content')}
        readOnly={readOnly || !blocks.some(block => block.editable)}
        takeRestoredSelection={takeRestoredSelection}
        onSelect={capture}
        onInput={(next, range) => commit(next, selection ?? range, range, true)}
        onInsert={insert}
        onShortcut={shortcut}
      />
    </div>
  );
}
