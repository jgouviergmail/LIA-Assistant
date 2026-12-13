'use client';

import { useTheme } from 'next-themes';
import { Toaster as Sonner } from 'sonner';
import { useTranslation } from 'react-i18next';

type ToasterProps = React.ComponentProps<typeof Sonner>;

/**
 * Shared glass material; Sonner retains timers, stacking, swipe and live announcements.
 *
 * Several notices stack, the newest in front, unfolding under the pointer or the keyboard
 * (alt+T): unfolded at rest, four acts in a row laid their notices over the next one's control
 * for five seconds each, at every width up to 1280 px (measured 2026-12-09, ADR-414). Folded,
 * every notice keeps its own action and is announced as before.
 */
const Toaster = ({ ...props }: ToasterProps) => {
  const { theme = 'system' } = useTheme();
  const { t } = useTranslation();

  return (
    <Sonner
      theme={theme as ToasterProps['theme']}
      className="toaster group"
      position="top-center"
      expand={false}
      visibleToasts={4}
      gap={16}
      offset={32}
      duration={5000}
      closeButton={true}
      toastOptions={{
        // Native Sonner paint is unlayered and overrides Tailwind's layers.
        // Its supported unstyled boundary leaves behaviour with the library.
        unstyled: true,
        closeButtonAriaLabel: t('common.close'),
        classNames: {
          toast: 'lia-overlay-surface lia-notification rounded-surface border text-foreground',
          content: 'min-w-0 flex-1',
          icon: 'lia-notification-icon',
          title: 'text-sm font-semibold leading-relaxed',
          description: 'mt-1 text-sm leading-relaxed text-foreground/80',
          actionButton:
            'inline-flex min-h-11 items-center justify-center rounded-lg bg-primary px-3 text-sm font-semibold text-primary-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
          cancelButton:
            'inline-flex min-h-11 items-center justify-center rounded-lg bg-muted px-3 text-sm font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
          closeButton:
            'lia-notification-close inline-flex h-11 w-11 items-center justify-center rounded-lg text-foreground/80 hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
        },
      }}
      {...props}
    />
  );
};

export { Toaster };
