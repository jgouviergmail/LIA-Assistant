'use client';

/** Shared command order and line for TV, Cinema and Stream. */
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { SearchInput } from '@/components/ui/search-input';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { MEDIA_FILM_SEARCH_MAX_CHARS } from '@/types/media-stream';

/**
 * The search and the section's acts on ONE line at every width (owner, 2026-12-05: pressing « My
 * genres » counted a filter on « Filters », and the line broke in two on a phone): the acts keep
 * their size, the search gives way — it takes what they leave, down to nothing wider than it.
 */
export function MediaQueryBar({ search, actions }: { search?: ReactNode; actions: ReactNode }) {
  return (
    <div className="flex items-center gap-2">
      {search ? <div className="min-w-0 flex-1">{search}</div> : null}
      <div className="ml-auto flex shrink-0 items-center gap-2">{actions}</div>
    </div>
  );
}

/**
 * Provider reads are explicit; editing and clearing a draft never submits it. The read is asked by
 * Enter — the search key of a phone's keyboard — with no button of its own, as the guide's search
 * has none (owner, 2026-12-05): the field alone on its line.
 */
export function MediaTitleField({
  value,
  onChange,
  onSearch,
  label,
  placeholder,
  scope,
}: {
  value: string;
  onChange: (value: string) => void;
  onSearch: () => void;
  label: string;
  placeholder: string;
  scope: string;
}) {
  const { t } = useTranslation();
  return (
    <form
      role="search"
      aria-label={label}
      onSubmit={event => {
        event.preventDefault();
        if (value.trim()) onSearch();
      }}
    >
      {/* One field, no submit button: Enter submits it (the form's implicit submission). */}
      <SearchInput
        value={value}
        onSearchChange={onChange}
        debounceMs={0}
        maxLength={MEDIA_FILM_SEARCH_MAX_CHARS}
        aria-label={label}
        placeholder={placeholder}
        clearLabel={t('media.tv.filters.search_clear')}
        enterKeyHint="search"
        {...focusKeyProps(scope, 'input')}
      />
    </form>
  );
}
