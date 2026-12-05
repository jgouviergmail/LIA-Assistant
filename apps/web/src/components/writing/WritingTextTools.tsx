'use client';

import { useMemo, useState, type RefObject } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Pagination } from '@/components/ui/pagination';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { nextWritingMatch, writingHeadings } from '@/lib/writing/selection';

const HEADINGS_PER_PAGE = 20;

export function WritingTextTools({
  lng,
  text,
  editor,
  markdown,
  readOnly,
  selection,
  onSelect,
  onChange,
}: {
  lng: Language;
  text: string;
  editor: RefObject<HTMLTextAreaElement | null>;
  markdown: boolean;
  readOnly: boolean;
  selection: string;
  onSelect: (editor: HTMLTextAreaElement) => void;
  /** The field's words changed: its value and its caret are read from it. */
  onChange: (editor: HTMLTextAreaElement) => void;
}) {
  const { t } = useTranslation(lng);
  const [query, setQuery] = useState('');
  const [replacement, setReplacement] = useState('');
  const [absent, setAbsent] = useState(false);
  const headings = useMemo(() => (markdown ? writingHeadings(text) : []), [markdown, text]);
  const [page, setPage] = useState(1);
  const pages = Math.ceil(headings.length / HEADINGS_PER_PAGE);
  const currentPage = Math.min(page, pages);
  const first = (currentPage - 1) * HEADINGS_PER_PAGE;

  function jump(start: number, end = start) {
    const field = editor.current;
    if (!field) return;
    field.focus();
    field.setSelectionRange(start, end);
    onSelect(field);
  }

  function next() {
    const field = editor.current;
    if (!field) return;
    const match = nextWritingMatch(field.value, query, field.selectionEnd);
    setAbsent(!match);
    if (match) jump(match.start, match.end);
  }

  function replace() {
    const field = editor.current;
    if (!field || readOnly || !query) return;
    const { value, selectionStart, selectionEnd } = field;
    if (value.slice(selectionStart, selectionEnd) !== query) return;
    field.setRangeText(replacement, selectionStart, selectionEnd, 'end');
    field.focus();
    onChange(field);
  }

  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <details className="rounded-lg border p-2 text-sm">
        <summary className="cursor-pointer font-medium">{t('writing.findReplace')}</summary>
        <div className="mt-2 space-y-2">
          <Input
            label={t('writing.findText')}
            value={query}
            onChange={event => {
              setQuery(event.currentTarget.value);
              setAbsent(false);
            }}
          />
          <Button size="sm" variant="outline" onClick={next} disabled={!query}>
            {t('writing.findNext')}
          </Button>
          {absent && <p role="status">{t('writing.noMatch')}</p>}
          {!readOnly && (
            <>
              <Input
                label={t('writing.replacementText')}
                value={replacement}
                onChange={event => setReplacement(event.currentTarget.value)}
              />
              <Button
                size="sm"
                variant="outline"
                onClick={replace}
                disabled={!query || selection !== query}
              >
                {t('writing.replaceMatch')}
              </Button>
            </>
          )}
        </div>
      </details>
      {headings.length > 0 && (
        <details className="rounded-lg border p-2 text-sm">
          <summary className="cursor-pointer font-medium">{t('writing.outline')}</summary>
          <ul className="mt-2 space-y-1">
            {headings.slice(first, first + HEADINGS_PER_PAGE).map(heading => (
              <li key={heading.offset}>
                <Button
                  className="h-auto w-full justify-start text-wrap text-start"
                  variant="ghost"
                  onClick={() => jump(heading.offset)}
                >
                  {heading.title}
                </Button>
              </li>
            ))}
          </ul>
          {pages > 1 && (
            <Pagination currentPage={currentPage} totalPages={pages} onPageChange={setPage} />
          )}
        </details>
      )}
    </div>
  );
}
