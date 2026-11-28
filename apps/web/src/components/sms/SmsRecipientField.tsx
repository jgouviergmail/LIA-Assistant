'use client';

/**
 * The SMS recipient field (spec 2026-11-18, § 5.6, § 5.7): chosen numbers as chips, one more
 * typed at a time.
 *
 * Typing a name or digits offers the mobile lines of the person's contacts — the server's
 * match, on the shared suggestion list (`ui/suggestion-list`, « Send by e-mail »'s too). A
 * typed number is read by the server: a line that can receive an SMS is offered as itself, in
 * E.164; one that cannot says why (a landline, a premium-rate number…), and nothing is added
 * by guess. Backspace in an empty field takes the last chip back; a chip removed by its button
 * gives the focus back to the field, never to the page.
 */
import { useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { X } from '@/lib/icons';
import { Input } from '@/components/ui/input';
import { SuggestionList, useSuggestionNavigation } from '@/components/ui/suggestion-list';
import { useSmsRecipientSuggestions } from '@/hooks/useSmsRecipientSuggestions';
import type { SmsRecipientSuggestions } from '@/types/sms';

export interface SmsRecipient {
  /** The E.164 line the SMS goes to. */
  line: string;
  /** Who it is, or the line itself. */
  name: string;
}

interface Offer extends SmsRecipient {
  key: string;
  typed: boolean;
}

/** What the list offers: a typed line that can be texted first, then the contacts' lines. */
function offersFrom(found: SmsRecipientSuggestions, chosen: ReadonlySet<string>): Offer[] {
  const typed = found.typed?.line && !chosen.has(found.typed.line) ? [found.typed.line] : [];
  return [
    ...typed.map(line => ({ key: `typed:${line}`, line, name: line, typed: true })),
    ...found.suggestions
      .filter(item => !chosen.has(item.line) && item.line !== found.typed?.line)
      .map(item => ({ key: item.line, line: item.line, name: item.name, typed: false })),
  ];
}

/** Why a typed number cannot be texted, as the key that tells it; null when it can. */
function refusalKey(typed: SmsRecipientSuggestions['typed']): string | null {
  if (!typed || typed.line) return null;
  return typed.kind === 'invalid' && typed.region === null
    ? 'sms.send.line.no_region'
    : `sms.send.line.${typed.kind}`;
}

export interface SmsRecipientFieldProps {
  value: readonly SmsRecipient[];
  onChange: (value: SmsRecipient[]) => void;
  /** The published bound of one submission. */
  max: number;
  /** The published shortest name query. */
  minChars: number;
  /** Already translated. */
  label: string;
  /** What the field starts searching for (a thread's person, a link's number). */
  initialQuery?: string;
}

export function SmsRecipientField({
  value,
  onChange,
  max,
  minChars,
  label,
  initialQuery = '',
}: SmsRecipientFieldProps) {
  const { t } = useTranslation();
  const hintId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState(initialQuery);
  const full = value.length >= max;
  const found = useSmsRecipientSuggestions(query, !full, minChars);
  const chosen = new Set(value.map(recipient => recipient.line));
  const typed = found.typed;
  const offers = offersFrom(found, chosen);

  const add = (offer: Offer) => {
    onChange([...value, { line: offer.line, name: offer.name }]);
    setQuery('');
  };
  const pick = (index: number) => add(offers[index]);
  const navigation = useSuggestionNavigation(
    offers.map(offer => offer.key),
    pick
  );
  const reason = refusalKey(typed);
  const refused = reason ? t(reason) : null;

  return (
    <div className="space-y-2">
      {value.length > 0 && (
        <ul aria-label={t('sms.send.recipients_label')} className="flex flex-wrap gap-2">
          {value.map(recipient => (
            <li
              key={recipient.line}
              className="flex min-w-0 items-center gap-1 rounded-full border bg-card py-1 pl-3 pr-1 text-sm"
            >
              <span className="min-w-0 truncate">
                {recipient.name}
                {recipient.name !== recipient.line && (
                  <span className="ml-1 text-xs text-muted-foreground">{recipient.line}</span>
                )}
              </span>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                aria-label={t('sms.send.remove_recipient', { name: recipient.name })}
                onClick={() => {
                  onChange(value.filter(kept => kept.line !== recipient.line));
                  // The button goes with its chip: the focus stays in the field, not on the page.
                  inputRef.current?.focus();
                }}
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="relative">
        <Input
          ref={inputRef}
          label={label}
          placeholder={t('sms.send.recipient_placeholder')}
          value={query}
          {...navigation.inputProps}
          aria-describedby={hintId}
          aria-disabled={full || undefined}
          readOnly={full}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          onChange={event => {
            setQuery(event.target.value);
            navigation.setOpen(true);
          }}
          onFocus={() => navigation.setOpen(true)}
          onBlur={() => navigation.setOpen(false)}
          onKeyDown={event => {
            if (navigation.onKeyDown(event)) return;
            if (event.key === 'Enter' && typed?.line && !chosen.has(typed.line)) {
              event.preventDefault();
              add({ key: `typed:${typed.line}`, line: typed.line, name: typed.line, typed: true });
              return;
            }
            if (event.key === 'Backspace' && query === '' && value.length > 0)
              onChange(value.slice(0, -1));
          }}
        />
        <SuggestionList
          navigation={navigation}
          items={offers}
          keyOf={offer => offer.key}
          label={t('sms.send.suggestions_label')}
          render={offer =>
            offer.typed
              ? { primary: offer.line, secondary: t('sms.send.typed_number') }
              : { primary: offer.name, secondary: offer.line }
          }
          onPick={pick}
          footer={found.truncated ? t('email_share.suggestions_truncated') : undefined}
        />
      </div>
      <p id={hintId} className="text-xs text-muted-foreground">
        {full ? t('sms.send.recipients_full', { max }) : t('sms.send.recipients_hint')}
      </p>
      <p role="status" className={refused ? 'text-sm text-destructive' : 'sr-only'}>
        {refused ??
          (navigation.expanded ? t('sms.send.suggestions_count', { count: offers.length }) : '')}
      </p>
    </div>
  );
}
