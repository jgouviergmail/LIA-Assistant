'use client';

/**
 * How many items a page holds: a short list beside the pager, kept by whoever mounts it
 * (the News feed first, then Stream: owner, 2026-12-02 — a reader chooses how far a page
 * goes rather than turning pages to browse).
 *
 * It resolves no string of its own: the caller names what a page holds.
 */

import { useId } from 'react';
import { Label } from '@/components/ui/label';
import { NativeSelect } from '@/components/ui/native-select';
import type { Language } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';

export function PageSizeChoice({
  label,
  size,
  sizes,
  lng,
  onSize,
  selectProps,
}: {
  /** What a page holds, already translated (« Articles per page »). */
  label: string;
  size: number;
  /** The sizes offered, ascending. */
  sizes: readonly number[];
  lng: Language;
  onSize: (size: number) => void;
  /** Attributes for the list itself: the focus key a pager keeps the keyboard by. */
  selectProps?: Record<string, string>;
}) {
  const id = useId();
  return (
    <div className="flex items-center gap-2">
      <Label htmlFor={id} className="font-normal text-muted-foreground">
        {label}
      </Label>
      {/* The wrapper bounds the list: a field's own width is not what a row measures. */}
      <div className="w-[5.25rem] shrink-0">
        <NativeSelect
          id={id}
          {...selectProps}
          value={size}
          onChange={event => onSize(Number(event.target.value))}
        >
          {sizes.map(value => (
            <option key={value} value={value}>
              {formatNumber(value, lng)}
            </option>
          ))}
        </NativeSelect>
      </div>
    </div>
  );
}
