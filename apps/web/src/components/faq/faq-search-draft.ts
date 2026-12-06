'use client';

/**
 * The words typed in a FAQ's search, kept by its field alone (owner, 2026-12-05).
 *
 * A FAQ draws hundreds of questions: held by the page, every letter typed drew them all again,
 * and the typing lagged even once the search waited for Enter. Held by the field, a keystroke
 * draws the field and nothing else; the FAQ hears of the search on Enter (the search key of a
 * phone's keyboard), and at once when the field is emptied — its ×, Escape, its last letter
 * erased — which leaves the search.
 */

import { useState, type FormEvent } from 'react';

export interface FaqSearchDraft {
  /** What the field shows. */
  draft: string;
  /** The field's words changed. */
  change: (value: string) => void;
  /** The field's form was sent (Enter). */
  submit: (event: FormEvent<HTMLFormElement>) => void;
}

/**
 * @param onSearch - What the FAQ searches, trimmed; empty to leave the search.
 */
export function useFaqSearchDraft(onSearch: (query: string) => void): FaqSearchDraft {
  const [draft, setDraft] = useState('');
  return {
    draft,
    change: value => {
      setDraft(value);
      if (!value.trim()) onSearch('');
    },
    submit: event => {
      event.preventDefault();
      onSearch(draft.trim());
    },
  };
}
