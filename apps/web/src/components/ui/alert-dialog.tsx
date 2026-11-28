'use client';

import * as React from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { SelectionHost } from '@/components/selection-assist/SelectionHost';
import { Dialog } from './dialog';
import { useDialogFocusReturn } from './dialog-focus';
import { cn } from '@/lib/utils';
import { buttonVariants } from '@/components/ui/button-variants';
import type { VariantProps } from 'class-variance-authority';

/**
 * The confirm and dismiss buttons take a `variant`, like every other button.
 *
 * Without it, `AlertDialogAction` rendered the primary blue whatever it was
 * confirming — including an irreversible deletion — and the only way to change
 * that was to re-write the classes at the call site. Eight sites did, and three
 * of them dropped the foreground token while doing so; one reached for a raw
 * `bg-orange-600`. Passing the variant through `buttonVariants` puts those
 * buttons back inside the design-system contrast guard.
 */
type AlertDialogButtonProps = React.ComponentPropsWithoutRef<typeof DialogPrimitive.Close> &
  Pick<VariantProps<typeof buttonVariants>, 'variant' | 'size'>;

const AlertDialog = Dialog;

const AlertDialogTrigger = DialogPrimitive.Trigger;

const AlertDialogPortal = DialogPrimitive.Portal;

const AlertDialogOverlay = React.forwardRef<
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
AlertDialogOverlay.displayName = DialogPrimitive.Overlay.displayName;

const AlertDialogContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>
>(({ className, children, onOpenAutoFocus, onCloseAutoFocus, ...props }, ref) => {
  const selectionHost = React.useId();
  const focusReturn = useDialogFocusReturn(onOpenAutoFocus, onCloseAutoFocus);
  return (
    <AlertDialogPortal>
      <AlertDialogOverlay />
      <DialogPrimitive.Content
        ref={ref}
        data-selection-host={selectionHost}
        {...focusReturn}
        // This wrapper is built on `@radix-ui/react-dialog` rather than pulling
        // in `react-alert-dialog` — a deliberate dependency saving. The one
        // semantic that does NOT carry over is the role: a plain `dialog` is
        // announced passively, while an irreversible choice (delete a
        // conversation, disconnect a service, erase an account) should interrupt
        // and be read out. Radix already wires `aria-labelledby` /
        // `aria-describedby` from the Title and Description, which is what
        // `alertdialog` requires.
        role="alertdialog"
        // One column that may shrink below its content, as every dialog's (`dialog.tsx`).
        className={cn(
          'fixed left-[50%] top-[50%] z-50 grid w-[calc(100%-1.5rem)] max-w-lg grid-cols-[minmax(0,1fr)] translate-x-[-50%] translate-y-[-50%] gap-4 border lia-overlay-surface p-6 duration-200 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[state=closed]:slide-out-to-left-1/2 data-[state=closed]:slide-out-to-top-[48%] data-[state=open]:slide-in-from-left-1/2 data-[state=open]:slide-in-from-top-[48%] rounded-surface max-h-[calc(100dvh-2rem)] overflow-y-auto',
          className
        )}
        {...props}
      >
        {children}
        <SelectionHost id={selectionHost} />
      </DialogPrimitive.Content>
    </AlertDialogPortal>
  );
});
AlertDialogContent.displayName = DialogPrimitive.Content.displayName;

const AlertDialogHeader = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div className={cn('flex flex-col space-y-2 text-center sm:text-left', className)} {...props} />
);
AlertDialogHeader.displayName = 'AlertDialogHeader';

const AlertDialogFooter = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn('flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2', className)}
    {...props}
  />
);
AlertDialogFooter.displayName = 'AlertDialogFooter';

const AlertDialogTitle = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Title>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Title>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Title
    ref={ref}
    // A word wider than the dialog wraps, as in every dialog's title (`dialog.tsx`).
    className={cn('text-lg font-semibold wrap-anywhere', className)}
    {...props}
  />
));
AlertDialogTitle.displayName = DialogPrimitive.Title.displayName;

const AlertDialogDescription = React.forwardRef<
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
AlertDialogDescription.displayName = DialogPrimitive.Description.displayName;

const AlertDialogAction = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Close>,
  AlertDialogButtonProps
>(({ className, variant, size, ...props }, ref) => (
  <DialogPrimitive.Close
    ref={ref}
    className={cn(buttonVariants({ variant, size }), className)}
    {...props}
  />
));
AlertDialogAction.displayName = 'AlertDialogAction';

const AlertDialogCancel = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Close>,
  AlertDialogButtonProps
>(({ className, variant = 'outline', size, ...props }, ref) => (
  <DialogPrimitive.Close
    ref={ref}
    className={cn(buttonVariants({ variant, size }), 'mt-2 sm:mt-0', className)}
    {...props}
  />
));
AlertDialogCancel.displayName = 'AlertDialogCancel';

export {
  AlertDialog,
  AlertDialogPortal,
  AlertDialogOverlay,
  AlertDialogTrigger,
  AlertDialogContent,
  AlertDialogHeader,
  AlertDialogFooter,
  AlertDialogTitle,
  AlertDialogDescription,
  AlertDialogAction,
  AlertDialogCancel,
};
