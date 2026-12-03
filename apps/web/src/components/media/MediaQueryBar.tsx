'use client';

/** Shared command order and wrapping for TV, Cinema and Stream. */
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { SearchInput } from '@/components/ui/search-input';
import { focusKeyProps } from '@/hooks/useFocusKeeper';
import { Search } from '@/lib/icons';
import { MEDIA_FILM_SEARCH_MAX_CHARS } from '@/types/media-stream';

export function MediaQueryBar({ search, actions }: { search?: ReactNode; actions: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {search ? <div className="min-w-0 flex-[1_1_12rem]">{search}</div> : null}
      <div className="ml-auto flex shrink-0 items-center gap-2">{actions}</div>
    </div>
  );
}

/** Provider reads are explicit; editing and clearing a draft never submits it. */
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
      className="flex gap-2"
      role="search"
      aria-label={label}
      onSubmit={event => {
        event.preventDefault();
        if (value.trim()) onSearch();
      }}
    >
      <div className="min-w-0 flex-1">
        <SearchInput
          value={value}
          onSearchChange={onChange}
          debounceMs={0}
          maxLength={MEDIA_FILM_SEARCH_MAX_CHARS}
          aria-label={label}
          placeholder={placeholder}
          clearLabel={t('media.tv.filters.search_clear')}
          {...focusKeyProps(scope, 'input')}
        />
      </div>
      <Button
        type="submit"
        variant="outline"
        size="icon"
        aria-label={t('common.search')}
        title={t('common.search')}
        aria-disabled={!value.trim()}
        {...focusKeyProps(scope, 'submit')}
      >
        <Search aria-hidden="true" />
      </Button>
    </form>
  );
}
