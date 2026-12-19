'use client';

import { useEffect, useRef, useState } from 'react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { NativeSelect } from '@/components/ui/native-select';
import { useTranslation } from '@/i18n/client';
import { CalendarDays, CircleCheck, Search, Tag, Waypoints } from '@/lib/icons';
import type { Language } from '@/i18n/settings';
import { discussionSourceSchema } from '@/types/proactive-discussions';

/** How long typing must pause before the search applies itself: one read per search. */
export const DISCUSSION_SEARCH_DELAY_MS = 400;

/** The filters a read carries: blank values dropped, the search trimmed. */
export function appliedFilters(draft: Record<string, string>): Record<string, string> {
  return Object.fromEntries(
    Object.entries(draft)
      .map(([key, value]) => [key, key === 'query' ? value.trim() : value] as const)
      .filter(([, value]) => value)
  );
}

function sameFilters(left: Record<string, string>, right: Record<string, string>): boolean {
  const keys = Object.keys(left);
  return keys.length === Object.keys(right).length && keys.every(key => left[key] === right[key]);
}

/** The context filters: each applies as soon as it changes, the search once typing pauses. */
export function DiscussionContextFilters({
  lng,
  filters,
  onChange,
}: {
  lng: Language;
  filters: Record<string, string>;
  onChange: (filters: Record<string, string>) => void;
}) {
  const { t } = useTranslation(lng);
  const [draft, setDraft] = useState(filters);
  const latest = useRef(filters);
  const applied = useRef(appliedFilters(filters));
  const pending = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(pending.current), []);
  function apply(next: Record<string, string>) {
    clearTimeout(pending.current);
    const value = appliedFilters(next);
    // The same selection read again would only reset the page the person is on.
    if (sameFilters(value, applied.current)) return;
    applied.current = value;
    onChange(value);
  }
  function change(key: string, value: string) {
    const next = { ...latest.current, [key]: value };
    latest.current = next;
    setDraft(next);
    if (key !== 'query') {
      apply(next);
      return;
    }
    clearTimeout(pending.current);
    pending.current = setTimeout(() => apply(next), DISCUSSION_SEARCH_DELAY_MS);
  }
  return (
    <form
      className="grid min-w-0 gap-4 sm:grid-cols-2"
      onSubmit={event => {
        // Enter applies the search at once, without waiting for the pause.
        event.preventDefault();
        apply(latest.current);
      }}
    >
      <div className="min-w-0 sm:col-span-2">
        <Input
          id="discussion-context-query"
          label={t('discussions.filters.search')}
          labelIcon={Search}
          type="search"
          maxLength={160}
          value={draft.query ?? ''}
          onChange={event => change('query', event.target.value)}
        />
      </div>
      <div className="min-w-0">
        <NativeSelect
          id="discussion-context-source"
          label={t('discussions.filters.source')}
          labelIcon={Waypoints}
          value={draft.source ?? ''}
          onChange={event => change('source', event.target.value)}
        >
          <option value="">{t('discussions.filters.all')}</option>
          {discussionSourceSchema.options.map(source => (
            <option key={source} value={source}>
              {t(`discussions.sources.${source}`)}
            </option>
          ))}
        </NativeSelect>
      </div>
      <div className="min-w-0">
        <NativeSelect
          id="discussion-context-kind"
          label={t('discussions.filters.kind')}
          labelIcon={Tag}
          value={draft.kind ?? ''}
          onChange={event => change('kind', event.target.value)}
        >
          <option value="">{t('discussions.filters.all')}</option>
          {['observation', 'episode', 'pattern'].map(kind => (
            <option key={kind} value={kind}>
              {t(`discussions.kinds.${kind}`)}
            </option>
          ))}
        </NativeSelect>
      </div>
      <div className="min-w-0">
        <NativeSelect
          id="discussion-context-use"
          label={t('discussions.filters.usability')}
          labelIcon={CircleCheck}
          value={draft.usable ?? ''}
          onChange={event => change('usable', event.target.value)}
        >
          <option value="">{t('discussions.filters.all')}</option>
          <option value="true">{t('discussions.usable')}</option>
          <option value="false">{t('discussions.excluded')}</option>
        </NativeSelect>
      </div>
      <div className="min-w-0">
        <Input
          id="discussion-context-created"
          label={t('discussions.filters.created_from')}
          labelIcon={CalendarDays}
          type="date"
          value={draft.created_from?.slice(0, 10) ?? ''}
          onChange={event =>
            change('created_from', event.target.value ? `${event.target.value}T00:00:00Z` : '')
          }
        />
      </div>
      <div className="flex flex-wrap gap-2 sm:col-span-2">
        <Button
          variant="outline"
          size="sm"
          type="button"
          onClick={() => {
            latest.current = {};
            setDraft({});
            apply({});
          }}
        >
          {t('discussions.filters.reset')}
        </Button>
      </div>
    </form>
  );
}
