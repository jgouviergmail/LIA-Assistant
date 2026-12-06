'use client';

import {
  useCallback,
  useEffect,
  useEffectEvent,
  useId,
  useLayoutEffect,
  useRef,
  type ReactNode,
  type RefObject,
} from 'react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { FilePenLine, FileText } from '@/lib/icons';
import type { WritingDraft } from '@/hooks/useWritingDraft';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { documentMayTakeFocus, type WritingLanding } from '@/lib/writing/first-change';
import { describeWritingSelection } from '@/lib/writing/selection';
import { formatTextSelection, type TextFormat } from '@/lib/writing/formatting';
import { revealTextareaOffset } from '@/lib/writing/textarea-reveal';
import type { WritingSelection } from '@/types/writing';
import { WritingToolbarLead } from './NativeWordTools';
import { WordParagraphs } from './WordParagraphs';
import { WritingContentField } from './WritingContentField';
import { WritingFormatBar } from './WritingFormatBar';
import { WritingProtection } from './WritingProtection';
import { WritingTextTools } from './WritingTextTools';
import { useWritingToolPresentation } from './WritingTools';

function selectedPhrase(draft: WritingDraft, selection: WritingSelection | null): string {
  if (!selection) return '';
  const { blockId, start, end } = selection;
  if (selection.endBlockId !== undefined) {
    const last = selection.endBlockId;
    return draft.blocks
      .filter(block => block.id >= (blockId ?? 0) && block.id <= last)
      .map(block =>
        block.text.slice(block.id === blockId ? start : 0, block.id === last ? end : undefined)
      )
      .join('\n');
  }
  const source =
    blockId === undefined ? draft.text : draft.blocks.find(block => block.id === blockId)?.text;
  return source?.slice(start, end) ?? '';
}

export function WritingEditorContent({
  lng,
  saveStatus,
  draft,
  editor,
  readOnly,
  selection,
  onSelect,
  nativeEditor,
  proposalReader,
  reading = false,
  landing,
  onLanded,
}: {
  lng: Language;
  saveStatus: ReactNode;
  draft: WritingDraft;
  editor: RefObject<HTMLTextAreaElement | null>;
  readOnly: boolean;
  selection: WritingSelection | null;
  onSelect: (selection: WritingSelection | null, refused?: boolean) => void;
  nativeEditor?: ReactNode;
  /** A text proposal the reader opens: it stands over the field, which stays mounted. */
  proposalReader?: ReactNode;
  /** The reader shows that proposal in place of the field. */
  reading?: boolean;
  /** Where to show the document once a version is open in it: the start of what changed. */
  landing?: WritingLanding | null;
  onLanded?: () => void;
}) {
  const { t } = useTranslation(lng);
  const { format, revision } = draft.base.document;
  const titleId = useId();
  const contentId = useId();
  const native = nativeEditor !== undefined;
  const land = useEffectEvent((target: WritingLanding) => {
    const field = editor.current;
    // A Word document without its native editor keeps the caret of its own paragraphs.
    if (field && format !== 'docx') {
      const focus = documentMayTakeFocus(field);
      if (target.place) {
        revealTextareaOffset(field, target.place.offset, focus);
        // A cursor placed by script raises no selection event: the workspace is told here.
        onSelect(describeWritingSelection(field, format === 'md'));
      } else if (focus) field.focus({ preventScroll: true });
    }
    onLanded?.();
  });
  // The version an accepted proposal wrote opens on the start of what it changed. The native
  // Word editor shows its own.
  useEffect(() => {
    if (landing && !reading && !native && landing.revision === revision) land(landing);
  }, [landing, reading, native, revision]);
  const ContentLabel = format === 'docx' || reading ? 'span' : Label;
  // The content's name, its saving state right after it, read as one phrase: the state starts
  // in lower case (owner, 2026-12-05). A version found elsewhere opens on its own line.
  const contentHeader = (
    <div className="flex min-h-9 min-w-0 flex-wrap items-center gap-x-2 gap-y-1 [&>aside]:basis-full [&>div]:ms-0 [&>div]:justify-start [&_[role=status]]:text-start [&_[role=status]]:first-letter:lowercase">
      <ContentLabel
        htmlFor={format === 'docx' || reading ? undefined : contentId}
        className="flex items-center gap-2 text-sm font-medium"
      >
        <FileText className="size-4 shrink-0 text-primary" aria-hidden="true" />
        {t('writing.content')}
      </ContentLabel>
      {saveStatus}
    </div>
  );
  const { mobile } = useWritingToolPresentation();
  const phrase = selectedPhrase(draft, selection);
  const markdown = format === 'md';
  const captureTextSelection = (field: HTMLTextAreaElement) =>
    onSelect(describeWritingSelection(field, markdown));
  // The words and the caret that moved with them, told together: one render per keystroke,
  // never a second one when the field then reports its selection.
  const changeText = (field: HTMLTextAreaElement) => {
    draft.setText(field.value);
    captureTextSelection(field);
  };

  const formatText = (command: TextFormat) => {
    const field = editor.current;
    if (!field || readOnly || format === 'docx') return;
    const edit = formatTextSelection(
      format,
      field.value,
      field.selectionStart,
      field.selectionEnd,
      command
    );
    if (edit.value === field.value) return;
    field.setRangeText(edit.value, 0, field.value.length, 'end');
    field.focus();
    field.setSelectionRange(edit.start, edit.end);
    changeText(field);
  };
  // The bar holds no words: given a stable act it does not render on every keystroke, and a
  // press runs the formatting of the latest render.
  const latestFormat = useRef(formatText);
  useLayoutEffect(() => {
    latestFormat.current = formatText;
  });
  const onFormat = useCallback((command: TextFormat) => latestFormat.current(command), []);

  return (
    <>
      <div className="space-y-3">
        <Label htmlFor={titleId} className="flex items-center gap-2">
          <FilePenLine className="size-4 shrink-0 text-primary" aria-hidden="true" />
          {t('writing.documentTitle')}
        </Label>
        <Input
          id={titleId}
          value={draft.title}
          readOnly={readOnly}
          onChange={event => draft.setTitle(event.target.value)}
        />
      </div>
      {format === 'docx' && nativeEditor ? (
        mobile ? (
          <>
            {contentHeader}
            {nativeEditor}
          </>
        ) : (
          // Beside the page the header joins the zoom's row (owner, 2026-12-05).
          <WritingToolbarLead.Provider value={contentHeader}>
            {nativeEditor}
          </WritingToolbarLead.Provider>
        )
      ) : format === 'docx' ? (
        <WordParagraphs
          key={draft.base.word_source_revision ?? 'original'}
          lng={lng}
          contentHeader={contentHeader}
          blocks={draft.blocks}
          readOnly={readOnly}
          onSelect={onSelect}
          onReplace={blocks => draft.setBlocks(blocks)}
        />
      ) : (
        <>
          {reading && contentHeader}
          {/* One cell: the reader opens over the field without moving the page. */}
          <div className="grid min-w-0 [&>*]:col-start-1 [&>*]:row-start-1">
            {proposalReader}
            <div hidden={reading} className="min-w-0 space-y-4">
              <WritingFormatBar lng={lng} disabled={readOnly} format={format} onFormat={onFormat} />
              {contentHeader}
              <WritingContentField
                editor={editor}
                id={contentId}
                value={draft.text}
                onChange={event => changeText(event.currentTarget)}
                onSelect={event => captureTextSelection(event.currentTarget)}
                onFocus={event => captureTextSelection(event.currentTarget)}
                readOnly={readOnly}
                className="min-h-[54svh] resize-y"
              />
              <WritingTextTools
                lng={lng}
                text={draft.text}
                editor={editor}
                markdown={markdown}
                readOnly={readOnly}
                selection={phrase}
                onSelect={captureTextSelection}
                onChange={changeText}
              />
            </div>
          </div>
        </>
      )}
      <WritingProtection
        lng={lng}
        phrase={phrase}
        phrases={draft.phrases}
        onChange={phrases => draft.setPhrases(phrases)}
        disabled={readOnly}
        limit={draft.base.protected_phrase_limit}
        maxChars={draft.base.protected_phrase_max_chars}
      />
    </>
  );
}
