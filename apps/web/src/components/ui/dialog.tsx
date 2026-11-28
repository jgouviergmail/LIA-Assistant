'use client';

import * as React from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { SelectionHost } from '@/components/selection-assist/SelectionHost';
import { X } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import { cn } from '@/lib/utils';
import { DialogModalContext, InsideModalDialogContext, useDialogFocusReturn } from './dialog-focus';

const Dialog = (props: React.ComponentPropsWithoutRef<typeof DialogPrimitive.Root>) => (
  <DialogModalContext.Provider value={props.modal ?? true}>
    <InsideModalDialogContext.Provider value={props.modal ?? true}>
      <DialogPrimitive.Root {...props} />
    </InsideModalDialogContext.Provider>
  </DialogModalContext.Provider>
);

const DialogTrigger = DialogPrimitive.Trigger;

const DialogPortal = DialogPrimitive.Portal;

const DialogClose = DialogPrimitive.Close;

const DialogOverlay = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Overlay>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Overlay>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Overlay
    ref={ref}
    className={cn(
      'fixed inset-0 z-50 lia-overlay-backdrop data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
      className
    )}
    {...props}
  />
));
DialogOverlay.displayName = DialogPrimitive.Overlay.displayName;

/** A focused combobox whose list is open (`role="combobox"`, `aria-expanded="true"`). */
function isExpandedCombobox(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    target.getAttribute('role') === 'combobox' &&
    target.getAttribute('aria-expanded') === 'true'
  );
}

const DialogContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>
>(({ className, children, onEscapeKeyDown, onOpenAutoFocus, onCloseAutoFocus, ...props }, ref) => {
  // Shared primitives resolve every user-facing string from the locale —
  // the close control's accessible name was the one hardcoded holdout.
  const { t } = useTranslation();
  const selectionHost = React.useId();
  const focusReturn = useDialogFocusReturn(onOpenAutoFocus, onCloseAutoFocus);
  // One column that may shrink below its content (owner, 2026-11-14): an implicit grid track is
  // as wide as the longest unbreakable line inside it, and pushed a dialog past a phone's screen.
  return (
    <DialogPortal>
      <DialogOverlay />
      <DialogPrimitive.Content
        ref={ref}
        data-selection-host={selectionHost}
        {...focusReturn}
        className={cn(
          'fixed left-[50%] top-[50%] z-50 grid w-[calc(100%-1.5rem)] max-w-lg grid-cols-[minmax(0,1fr)] translate-x-[-50%] translate-y-[-50%] gap-4 border lia-overlay-surface p-6 duration-200 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[state=closed]:slide-out-to-left-1/2 data-[state=closed]:slide-out-to-top-[48%] data-[state=open]:slide-in-from-left-1/2 data-[state=open]:slide-in-from-top-[48%] rounded-surface max-h-[calc(100dvh-2rem)] overflow-y-auto',
          className
        )}
        onEscapeKeyDown={event => {
          // Radix listens in the CAPTURE phase, before the focused field: an
          // expanded combobox would lose its Escape to the dialog, and the
          // person their whole form. The list closes first; the next Escape
          // closes the dialog.
          if (isExpandedCombobox(event.target)) event.preventDefault();
          onEscapeKeyDown?.(event);
        }}
        {...props}
      >
        {children}
        <SelectionHost id={selectionHost} />
        <DialogPrimitive.Close className="absolute right-2 top-2 flex h-11 w-11 items-center justify-center rounded-lg opacity-80 ring-offset-background transition-opacity hover:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none data-[state=open]:bg-accent data-[state=open]:text-muted-foreground">
          <X className="h-4 w-4" aria-hidden="true" />
          <span className="sr-only">{t('common.close')}</span>
        </DialogPrimitive.Close>
      </DialogPrimitive.Content>
    </DialogPortal>
  );
});
DialogContent.displayName = DialogPrimitive.Content.displayName;

const DialogHeader = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn('flex flex-col space-y-1.5 pr-8 text-center sm:text-left', className)}
    {...props}
  />
);
DialogHeader.displayName = 'DialogHeader';

const DialogFooter = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn('flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2', className)}
    {...props}
  />
);
DialogFooter.displayName = 'DialogFooter';

const DialogTitle = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Title>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Title>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Title
    ref={ref}
    // A title or a description quotes what people named (a file, a discussion, a reminder):
    // a word wider than the dialog wraps, even beside an icon (owner, 2026-11-15).
    className={cn('text-lg font-semibold leading-none tracking-tight wrap-anywhere', className)}
    {...props}
  />
));
DialogTitle.displayName = DialogPrimitive.Title.displayName;

const DialogDescription = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Description>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Description>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Description
    ref={ref}
    // `text-foreground/80`, not `muted-foreground`: the dialog is translucent
    // glass (v1.27.0) over a dark overlay, and muted text measured 4.19:1 on
    // that composite in light mode (axe, 2026-09-24) — below the AA floor the
    // contrast contract holds every neutral surface to (docs/a11y/CONTRAST_TOKENS.md).
    className={cn('text-sm text-foreground/80 wrap-anywhere', className)}
    {...props}
  />
));
DialogDescription.displayName = DialogPrimitive.Description.displayName;

export {
  Dialog,
  DialogPortal,
  DialogOverlay,
  DialogTrigger,
  DialogClose,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
};
