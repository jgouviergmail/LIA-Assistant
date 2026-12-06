'use client';

import { useRef } from 'react';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { ChevronDown, Type } from '@/lib/icons';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { cn } from '@/lib/utils';

// Document RGB values stay identical across accounts and application themes.
const PALETTE = {
  black: '000000',
  gray: '808080',
  white: 'FFFFFF',
  red: 'FF0000',
  orange: 'FFA500',
  yellow: 'FFFF00',
  green: '008000',
  cyan: '00FFFF',
  blue: '0000FF',
  navy: '000080',
  purple: '800080',
  magenta: 'FF00FF',
} as const;

export function WordTextColor({
  lng,
  value,
  disabled,
  onChange,
  className,
}: {
  lng: Language;
  value?: string | null;
  disabled: boolean;
  onChange: (color: string) => void;
  /** The trigger's box where a layout sizes it (a phone's cell). */
  className?: string;
}) {
  const { t } = useTranslation(lng);
  const custom = useRef<HTMLInputElement>(null);
  const applied = useRef(false);
  const label = t('writing.formatting.color');
  const customLabel = t('writing.formatting.customColor');
  const choose = (rgb: string) => {
    applied.current = true;
    onChange(rgb);
  };
  return (
    <DropdownMenu
      onOpenChange={open => {
        if (open) applied.current = false;
      }}
    >
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          size="sm"
          variant="outline"
          aria-label={label}
          title={label}
          disabled={disabled}
          className={cn('h-8 gap-1 px-1.5', className)}
        >
          <span className="flex flex-col items-center" aria-hidden="true">
            <Type />
            <span
              className="h-1 w-5 rounded-sm border border-foreground/30"
              style={{ backgroundColor: '#' + (value ?? PALETTE.black) }}
            />
          </span>
          <ChevronDown className="size-3!" aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <input
        type="color"
        hidden
        ref={custom}
        aria-label={customLabel}
        disabled={disabled}
        value={'#' + (value ?? PALETTE.black)}
        onChange={event => choose(event.target.value.slice(1).toUpperCase())}
      />
      <DropdownMenuContent
        align="start"
        className="z-[70]"
        onCloseAutoFocus={event => {
          // The editor restores the formatted selection. Escape still returns to the trigger.
          if (applied.current) event.preventDefault();
        }}
      >
        <DropdownMenuLabel>{label}</DropdownMenuLabel>
        <DropdownMenuRadioGroup
          className="grid grid-cols-3 gap-0.5"
          value={value?.toUpperCase() ?? ''}
          onValueChange={choose}
        >
          {Object.entries(PALETTE).map(([name, rgb]) => {
            const colorName = t(`writing.formatting.colors.${name}`);
            return (
              <DropdownMenuRadioItem
                key={rgb}
                value={rgb}
                textValue={colorName}
                title={colorName}
                className="min-h-10 justify-start gap-1.5 px-2 text-xs data-[state=checked]:bg-accent [&>span:first-child]:hidden"
              >
                <span
                  aria-hidden="true"
                  className="size-4 shrink-0 rounded-sm border border-foreground/30"
                  style={{ backgroundColor: '#' + rgb }}
                />
                {colorName}
              </DropdownMenuRadioItem>
            );
          })}
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => custom.current?.click()}>{customLabel}…</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
