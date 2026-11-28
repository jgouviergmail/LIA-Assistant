'use client';

/**
 * ContactGroupsPicker — the groups a contact is in, chosen in its form (owner request 2026-11-26).
 *
 * Drawn as the application's other choosers draw their values (the SMS recipients' field): the
 * chosen groups as chips under the field's label, one more typed at a time (a chip above the label
 * read as the previous field's, seen at 390 px on 2026-11-26), the account's groups offered on the shared
 * suggestion list (`ui/suggestion-list`), never the browser's own. A typed name nobody holds is
 * offered first, as a group made when the contact is saved; Enter adds what is typed and never
 * submits the form; Backspace in an empty field takes the last chip back; a chip removed gives the
 * focus back to the field. Nothing leaves before the form is saved. While the contact's groups are
 * read the field waits; a read that failed says so, and the save leaves them as they are.
 */
import { X } from '@/lib/icons';
import { useId, useRef, useState, type RefObject } from 'react';

import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { SuggestionList, useSuggestionNavigation } from '@/components/ui/suggestion-list';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { groupNameKey, groupOffers, type GroupOffer } from '@/lib/workbench/contacts';
import type { WorkbenchContactGroup } from '@/lib/workbench/types';

export interface ContactGroupsPickerProps {
  lng: Language;
  /** The names chosen so far. */
  value: readonly string[];
  onChange: (next: string[]) => void;
  /** The account's groups: the names offered. */
  known: readonly WorkbenchContactGroup[];
  /** How many groups one save may name (the published bound). */
  max: number;
  nameMax: number | undefined;
  /** The contact's groups are being read. */
  loading?: boolean;
  /** They could not be read: they stay as they are. */
  unavailable?: boolean;
}

export function ContactGroupsPicker({
  lng,
  value,
  onChange,
  known,
  max,
  nameMax,
  loading = false,
  unavailable = false,
}: ContactGroupsPickerProps) {
  const { t } = useTranslation(lng);
  const hintId = useId();
  const fieldId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const waiting = loading || unavailable;
  const full = value.length >= max;
  const offers = waiting || full ? [] : groupOffers(known, value, query);

  const add = (name: string) => {
    const kept = name.trim();
    if (kept && !full && !value.some(held => groupNameKey(held) === groupNameKey(kept))) {
      onChange([...value, kept]);
    }
    setQuery('');
  };
  const pick = (index: number) => add(offers[index].name);
  const navigation = useSuggestionNavigation(
    offers.map(offer => offer.key),
    pick
  );
  return (
    <div className="space-y-3" aria-busy={loading || undefined}>
      <Label htmlFor={fieldId}>{t('workbench.contacts.groups.title')}</Label>
      {!waiting && <ChosenGroups lng={lng} value={value} onChange={onChange} fieldRef={inputRef} />}
      <div className="relative">
        <Input
          ref={inputRef}
          id={fieldId}
          placeholder={t('workbench.contacts.groups.add_placeholder')}
          value={query}
          maxLength={nameMax}
          {...navigation.inputProps}
          aria-describedby={hintId}
          aria-disabled={waiting || full || undefined}
          readOnly={waiting || full}
          autoComplete="off"
          enterKeyHint="done"
          onChange={event => {
            setQuery(event.target.value);
            navigation.setOpen(true);
          }}
          onFocus={() => navigation.setOpen(true)}
          onBlur={() => navigation.setOpen(false)}
          onKeyDown={event => {
            if (navigation.onKeyDown(event)) return;
            if (event.key === 'Enter') {
              // The form's own submit stays on its button: Enter here only adds the name.
              event.preventDefault();
              add(query);
              return;
            }
            if (event.key === 'Backspace' && query === '' && value.length > 0) {
              onChange(value.slice(0, -1));
            }
          }}
        />
        <SuggestionList
          navigation={navigation}
          items={offers}
          keyOf={offer => offer.key}
          label={t('workbench.contacts.groups.suggestions_label')}
          render={offer => offerLines(offer, t)}
          onPick={pick}
        />
        <p id={hintId} className="mt-2 text-xs text-muted-foreground">
          {pickerHint(t, { loading, unavailable, full, max })}
        </p>
      </div>
      <p role="status" className="sr-only">
        {navigation.expanded
          ? t('workbench.contacts.groups.suggestions_count', { count: offers.length })
          : ''}
      </p>
    </div>
  );
}

type Translate = ReturnType<typeof useTranslation>['t'];

/** The two lines of an offer: the group, then whether it is new, how many it holds, or neither. */
function offerLines(offer: GroupOffer, t: Translate) {
  let secondary = t('workbench.contacts.groups.existing');
  if (offer.typed) secondary = t('workbench.contacts.groups.new_group');
  else if (offer.count !== null) {
    secondary = t('workbench.contacts.groups.members', { count: offer.count });
  }
  return { primary: offer.name, secondary };
}

/** What the field says under it: how to use it, or why it waits. */
function pickerHint(
  t: Translate,
  state: { loading: boolean; unavailable: boolean; full: boolean; max: number }
): string {
  if (state.loading) return t('common.loading');
  if (state.unavailable) return t('workbench.contacts.groups.unavailable');
  if (state.full) return t('workbench.contacts.groups.full', { count: state.max });
  return t('workbench.contacts.groups.hint');
}

/** The chosen groups as chips, each taken back by its button; the focus returns to the field. */
function ChosenGroups({
  lng,
  value,
  onChange,
  fieldRef,
}: {
  lng: Language;
  value: readonly string[];
  onChange: (next: string[]) => void;
  fieldRef: RefObject<HTMLInputElement | null>;
}) {
  const { t } = useTranslation(lng);
  if (value.length === 0) return null;
  return (
    <ul aria-label={t('workbench.contacts.groups.chosen')} className="flex flex-wrap gap-2">
      {value.map(name => (
        <li
          key={groupNameKey(name)}
          className="flex min-w-0 items-center gap-1 rounded-full border bg-card py-1 pl-3 pr-1 text-sm"
        >
          <span className="min-w-0 truncate">{name}</span>
          <button
            type="button"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={t('workbench.contacts.groups.remove', { name })}
            onClick={() => {
              onChange(value.filter(held => held !== name));
              // The button goes with its chip: the focus stays in the field, not on the page.
              fieldRef.current?.focus();
            }}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </li>
      ))}
    </ul>
  );
}
