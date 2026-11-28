'use client';
import { useEffect, useEffectEvent, type RefObject } from 'react';
import { Hand } from '@/lib/icons';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { EMOTES, EMOTE_SYMBOLS, type EmoteKind } from './emote-catalogue';

/**
 * Paused gestures stay focusable: `aria-disabled` plus the handler guards refuse them,
 * because a native `disabled` would drop a focused control's focus to <body>.
 */
export function WorldEmoteControls({
  lng,
  canvasRef,
  disabled,
  open,
  onOpenChange,
  onSelect,
  onReturnFocus,
}: {
  lng: Language;
  canvasRef: RefObject<HTMLCanvasElement | null>;
  disabled: boolean;
  open: boolean;
  onOpenChange(open: boolean): void;
  onSelect(kind: EmoteKind): void;
  onReturnFocus(): void;
}) {
  const { t } = useTranslation(lng);
  const shortcut = useEffectEvent((event: KeyboardEvent) => {
    if (
      disabled ||
      document.hidden ||
      event.repeat ||
      event.altKey ||
      event.ctrlKey ||
      event.metaKey ||
      document.activeElement !== canvasRef.current
    )
      return;
    const index = /^Digit[1-6]$/.test(event.code) ? Number(event.code.slice(-1)) - 1 : -1;
    const kind = EMOTES[index];
    if (!kind) return;
    event.preventDefault();
    onSelect(kind);
  });
  useEffect(() => {
    document.addEventListener('keydown', shortcut);
    return () => document.removeEventListener('keydown', shortcut);
  }, []);
  return (
    <DropdownMenu
      open={open && !disabled}
      onOpenChange={next => {
        if (!disabled) onOpenChange(next);
      }}
    >
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="outline"
          size="icon"
          className="world-hud-button world-touch-button aria-disabled:opacity-50"
          aria-disabled={disabled}
          aria-label={t('world.emotes.title')}
          title={t('world.emotes.title')}
        >
          <Hand className="size-5" aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        side="right"
        sideOffset={8}
        align="start"
        onInteractOutside={event => event.preventDefault()}
        onCloseAutoFocus={event => {
          const anotherMenuFocused = document.activeElement?.matches(
            '.world-hud-button[aria-expanded="true"]'
          );
          if (disabled || anotherMenuFocused) event.preventDefault();
        }}
      >
        {EMOTES.map((kind, index) => (
          <DropdownMenuItem
            key={kind}
            className="min-h-11 gap-2"
            aria-keyshortcuts={String(index + 1)}
            onSelect={event => {
              event.preventDefault();
              if (disabled || document.hidden) return;
              onSelect(kind);
              onReturnFocus();
            }}
          >
            <span aria-hidden="true">{EMOTE_SYMBOLS[kind]}</span>
            {t('world.emotes.' + kind)}
            <kbd className="ml-auto pl-4 text-xs text-muted-foreground">{index + 1}</kbd>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
