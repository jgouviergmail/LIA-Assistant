'use client';

import * as React from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { SelectionHost } from '@/components/selection-assist/SelectionHost';
import { cn } from '@/lib/utils';
import { useTranslation } from '@/i18n/client';
import { type Language } from '@/i18n/settings';
import {
  DialogPortal,
  DialogOverlay,
  DialogTitle,
  DialogDescription,
} from '@/components/ui/dialog';

interface OnboardingDialogContentProps extends React.ComponentPropsWithoutRef<
  typeof DialogPrimitive.Content
> {
  /** Current language for accessibility translations */
  lng: Language;
}

/**
 * Custom DialogContent for the guided tour.
 *
 * Differences from standard DialogContent:
 * - No X button (the ways out are the tour's named buttons)
 * - Nearly the whole screen on a phone, a wide stage on a computer: two columns
 *   need the room (the tour's own sheet names this element its container)
 * - Flex layout for header/content/footer structure
 * - Includes visually hidden DialogTitle/Description for accessibility (i18n)
 * - Gives the keyboard back to what had it when the dialogue was drawn. Radix returns it to a
 *   dialogue's trigger, and this one has none: it is opened by a page (the help page's button)
 *   or by itself (a new account), so closing it dropped the keyboard on the page (seen in the
 *   browser on a tour replayed from the help page).
 */
export const OnboardingDialogContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  OnboardingDialogContentProps
>(({ className, children, lng, onCloseAutoFocus, ...props }, ref) => {
  const { t } = useTranslation(lng);
  const selectionHost = React.useId();
  // Read once, as the dialogue is first drawn: the dialogue itself then takes the keyboard.
  const [opener] = React.useState(() =>
    typeof document === 'undefined' ? null : document.activeElement
  );

  return (
    <DialogPortal>
      <DialogOverlay />
      <DialogPrimitive.Content
        ref={ref}
        data-selection-host={selectionHost}
        className={cn(
          // Base positioning
          'fixed left-[50%] top-[50%] z-50 translate-x-[-50%] translate-y-[-50%]',
          // Responsive sizing. On a computer the frame is 85 % of the window's height, and where
          // that is short (a laptop at 125 %: some 730 px) it takes what the window has, up to
          // 46rem: at 85 % three steps of eight scrolled there (measured at 1366 × 768).
          'w-[95vw] sm:w-[90vw] md:max-w-2xl lg:max-w-6xl',
          'h-[92dvh] sm:h-[88dvh] md:h-[min(100dvh_-_2rem,max(85dvh,46rem))]',
          // Layout - flex column for header/content/footer
          'flex flex-col overflow-hidden',
          // Style
          'border bg-background shadow-lg',
          'rounded-none sm:rounded-surface',
          // Animation
          'duration-200 data-[state=open]:animate-in data-[state=closed]:animate-out',
          'data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0',
          'data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95',
          className
        )}
        {...props}
        onCloseAutoFocus={event => {
          onCloseAutoFocus?.(event);
          if (event.defaultPrevented) return;
          // Ours to give back: Radix would look for a trigger, and find none.
          event.preventDefault();
          if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
        }}
      >
        {/* Visually hidden title/description for screen readers (accessibility) */}
        <DialogTitle className="sr-only">{t('onboarding.dialog_title')}</DialogTitle>
        <DialogDescription className="sr-only">
          {t('onboarding.dialog_description')}
        </DialogDescription>
        {children}
        <SelectionHost id={selectionHost} />
        {/* No DialogPrimitive.Close here - users must use explicit buttons */}
      </DialogPrimitive.Content>
    </DialogPortal>
  );
});
OnboardingDialogContent.displayName = 'OnboardingDialogContent';
