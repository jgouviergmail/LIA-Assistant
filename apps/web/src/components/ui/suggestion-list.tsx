'use client';

/**
 * The suggestion list a typed field opens: a WAI-ARIA combobox with a list, shared by every
 * recipient field (« Send by e-mail », the Tools' composer and the SMS composer).
 *
 * Arrows move, Enter picks, Escape closes the list (a dialog stays — `DialogContent` lets an
 * expanded combobox have its Escape first), Tab leaves. A new list starts with nothing
 * highlighted, so Enter never picks a line the person did not move to. A pick is made on
 * `mousedown`, whose default is prevented, so the field never loses the focus a phone keyboard
 * needs. The list scrolls into view once, when it opens, never while the person types on. The
 * primitive resolves no string of its own: the field names the list and its lines.
 */
import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { cn } from '@/lib/utils';

export interface SuggestionNavigation {
  /** The list is shown (open, and not empty). */
  expanded: boolean;
  /** The line the arrows moved to, or -1. */
  highlighted: number;
  listboxId: string;
  optionId: (index: number) => string;
  /** The combobox semantics the field spreads on its input. */
  inputProps: {
    role: 'combobox';
    'aria-expanded': boolean;
    'aria-controls': string;
    'aria-autocomplete': 'list';
    'aria-activedescendant': string | undefined;
  };
  /** Handles the list's keys; returns true when it consumed the key. */
  onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => boolean;
  setOpen: (open: boolean) => void;
  highlight: (index: number) => void;
}

/**
 * @param keys - One stable key per offered line, in order (their join is the list's identity).
 * @param onPick - Picks the line at an index.
 */
export function useSuggestionNavigation(
  keys: readonly string[],
  onPick: (index: number) => void
): SuggestionNavigation {
  const listboxId = useId();
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState({ list: '', index: -1 });
  const list = keys.join('\u0000');
  const expanded = open && keys.length > 0;
  const highlighted = expanded && cursor.list === list ? cursor.index : -1;
  const highlight = (index: number) => setCursor({ list, index });
  const optionId = (index: number) => `${listboxId}-option-${index}`;
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>): boolean => {
    const count = keys.length;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      if (count === 0) return false;
      event.preventDefault();
      setOpen(true);
      const step = event.key === 'ArrowDown' ? 1 : -1;
      highlight(highlighted < 0 && step < 0 ? count - 1 : (highlighted + step + count) % count);
      return true;
    }
    if (event.key === 'Enter' && highlighted >= 0) {
      event.preventDefault();
      onPick(highlighted);
      highlight(-1);
      return true;
    }
    if (event.key === 'Escape' && expanded) {
      event.preventDefault();
      setOpen(false);
      return true;
    }
    if (event.key === 'Tab') setOpen(false);
    return false;
  };
  return {
    expanded,
    highlighted,
    listboxId,
    optionId,
    inputProps: {
      role: 'combobox',
      'aria-expanded': expanded,
      'aria-controls': listboxId,
      'aria-autocomplete': 'list',
      'aria-activedescendant': highlighted >= 0 ? optionId(highlighted) : undefined,
    },
    onKeyDown,
    setOpen,
    highlight,
  };
}

export interface SuggestionListProps<T> {
  navigation: SuggestionNavigation;
  items: readonly T[];
  keyOf: (item: T) => string;
  /** Already translated: the list's accessible name. */
  label: string;
  /** The two lines of an option: who, and what goes in the field. */
  render: (item: T) => { primary: ReactNode; secondary: ReactNode };
  onPick: (index: number) => void;
  /** Already translated, shown under the list (a cut, a hint). */
  footer?: ReactNode;
}

export function SuggestionList<T>({
  navigation,
  items,
  keyOf,
  label,
  render,
  onPick,
  footer,
}: SuggestionListProps<T>) {
  const listRef = useRef<HTMLDivElement>(null);
  const { expanded, highlighted, listboxId, optionId, highlight } = navigation;
  // A field low in a scrolled frame (an event's guests, the last field of its form): the frame
  // scrolls just enough to show the list — once, when it opens (measured 2026-10-31).
  useEffect(() => {
    if (expanded) listRef.current?.scrollIntoView?.({ block: 'nearest' });
  }, [expanded]);
  if (!expanded) return null;
  return (
    <div
      ref={listRef}
      className="absolute z-10 mt-1 w-full overflow-hidden rounded-xl border border-border bg-popover shadow-lg"
    >
      <ul id={listboxId} role="listbox" aria-label={label} className="max-h-60 overflow-auto py-1">
        {items.map((item, index) => {
          const { primary, secondary } = render(item);
          return (
            <li
              key={keyOf(item)}
              id={optionId(index)}
              role="option"
              aria-selected={index === highlighted}
              // mousedown, not click: the pick happens before the field would blur, and the
              // prevented default keeps the focus.
              onMouseDown={event => {
                event.preventDefault();
                onPick(index);
                // As after Enter: the next list starts with nothing highlighted.
                highlight(-1);
              }}
              onMouseEnter={() => highlight(index)}
              className={cn(
                'flex min-h-11 cursor-pointer flex-col justify-center px-3 py-1.5',
                index === highlighted ? 'bg-muted' : 'hover:bg-muted'
              )}
            >
              <span className="truncate text-sm text-foreground">{primary}</span>
              <span className="truncate text-xs text-muted-foreground">{secondary}</span>
            </li>
          );
        })}
      </ul>
      {footer && (
        <p className="border-t border-border px-3 py-1.5 text-xs text-muted-foreground">{footer}</p>
      )}
    </div>
  );
}
