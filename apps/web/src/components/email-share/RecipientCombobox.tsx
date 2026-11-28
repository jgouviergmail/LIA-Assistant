'use client';

/**
 * The recipient field of « Send by e-mail », with contact suggestions
 * (ADR-321 amendment).
 *
 * The field stays what it was — free addresses, separated by commas,
 * semicolons or spaces — and, while one recipient is being typed, the
 * account's contacts matching it by name, first name or phone number are
 * offered; picking one puts its ADDRESS in place of what was typed and opens
 * the next recipient. What is matched, and how, is the server's
 * (`GET /email-share/recipients`): accents and punctuation are ignored there,
 * by the same fold that decides who is who elsewhere.
 *
 * The list's keys, its semantics and its pick on `mousedown` are the shared
 * suggestion list's (`ui/suggestion-list`), the SMS recipient field's too.
 */

import { useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Input } from '@/components/ui/input';
import { SuggestionList, useSuggestionNavigation } from '@/components/ui/suggestion-list';
import { useRecipientSuggestions } from '@/hooks/useRecipientSuggestions';
import { activeRecipient, insertRecipient, parseRecipients } from '@/lib/email-share/share';

export interface RecipientComboboxProps {
  value: string;
  onChange: (value: string) => void;
  /** Already translated. */
  label: string;
  placeholder: string;
  error?: string;
  /** The published shortest query. */
  minChars: number;
  /** The suggestions' door (`useRecipientSuggestions`); « Send by e-mail »'s by default. */
  suggestionsPath?: string;
  /**
   * The recipient being typed while the field has the focus, null once it
   * leaves: a name being typed to search is not yet a wrong address.
   */
  onTypingChange?: (query: string | null) => void;
  /** The form is leaving: the field keeps its words, focusable, and offers nothing. */
  readOnly?: boolean;
}

export function RecipientCombobox({
  value,
  onChange,
  label,
  placeholder,
  error,
  minChars,
  suggestionsPath,
  onTypingChange,
  readOnly = false,
}: RecipientComboboxProps) {
  const { t } = useTranslation();
  const inputRef = useRef<HTMLInputElement>(null);
  const pendingCaret = useRef<number | null>(null);
  const [caret, setCaret] = useState(value.length);

  const active = activeRecipient(value, caret);
  const { suggestions, truncated } = useRecipientSuggestions(
    active.query,
    true,
    minChars,
    suggestionsPath
  );
  // An address already in the field is not offered again.
  const chosen = new Set(
    parseRecipients(`${value.slice(0, active.start)} ${value.slice(active.end)}`).map(address =>
      address.toLowerCase()
    )
  );
  const offered = suggestions.filter(item => !chosen.has(item.email.toLowerCase()));

  const pick = (index: number) => {
    const next = insertRecipient(value, active, offered[index].email);
    pendingCaret.current = next.caret;
    setCaret(next.caret);
    onTypingChange?.('');
    onChange(next.value);
  };
  const navigation = useSuggestionNavigation(
    offered.map(item => item.email),
    pick
  );

  // After a pick, the caret goes after the inserted « , » — once React has
  // written the new value into the input.
  useLayoutEffect(() => {
    const at = pendingCaret.current;
    if (at === null || !inputRef.current) return;
    inputRef.current.setSelectionRange(at, at);
    pendingCaret.current = null;
  }, [value]);

  return (
    <div className="relative">
      <Input
        ref={inputRef}
        label={label}
        placeholder={placeholder}
        value={value}
        error={error}
        {...navigation.inputProps}
        inputMode="email"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        readOnly={readOnly}
        onChange={event => {
          const at = event.target.selectionStart ?? event.target.value.length;
          setCaret(at);
          navigation.setOpen(true);
          onTypingChange?.(activeRecipient(event.target.value, at).query);
          onChange(event.target.value);
        }}
        onSelect={event => {
          // The caret moved (click, arrows): the recipient being typed is
          // the one it now sits in.
          const field = event.currentTarget;
          const at = field.selectionStart ?? field.value.length;
          setCaret(at);
          onTypingChange?.(activeRecipient(field.value, at).query);
        }}
        onFocus={() => {
          navigation.setOpen(true);
          onTypingChange?.(active.query);
        }}
        onBlur={() => {
          navigation.setOpen(false);
          onTypingChange?.(null);
        }}
        onKeyDown={event => {
          // Read-only, a key picks nothing: the list is not offered.
          if (!readOnly) navigation.onKeyDown(event);
        }}
      />
      <SuggestionList
        navigation={navigation}
        items={readOnly ? [] : offered}
        keyOf={item => item.email}
        label={t('email_share.suggestions_label')}
        render={item => ({ primary: item.name, secondary: item.email })}
        onPick={pick}
        footer={truncated ? t('email_share.suggestions_truncated') : undefined}
      />
      <p role="status" className="sr-only">
        {navigation.expanded ? t('email_share.suggestions_count', { count: offered.length }) : ''}
      </p>
    </div>
  );
}
