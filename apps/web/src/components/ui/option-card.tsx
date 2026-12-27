'use client';

import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react';

import { Check } from '@/lib/icons';
import { MonochromeIcons } from '@/lib/icon-style-context';
import { cn } from '@/lib/utils';

/**
 * The one card a person picks among a few (owner rule 2026-11-24): a font, a theme, a
 * language, a mode, a bridge to pair. Eleven screens drew it by hand before, with a 1 or
 * 2 px edge, a shadow or none on hover, and the choice said by a ground and an edge, by a
 * ring, or by a round mark. One shape now, and ONE way to say the choice: a 1 px edge, the
 * control radius, and a chosen card wears the accent's edge and ground AND a check at its
 * end, so the choice is never said by a colour alone.
 *
 * What a chosen card IS for assistive technology is the caller's: a toggle among toggles is
 * `aria-pressed` (`selected` with the default `announce`), one value among values a person
 * moves between is `aria-current` (`announce="current"`, the language and time-zone lists).
 * Left without `selected`, the card is a plain action (the Hue bridge's modes).
 *
 * The leading picture is decorative; the title names the card; what the description, the
 * detail and the trailing slot say is read with it.
 */
export interface OptionCardProps extends Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  'title' | 'children'
> {
  /** Chosen or not; left out, the card is a plain action. */
  selected?: boolean;
  /** How the choice is announced: a toggle (`pressed`) or the current value (`current`). */
  announce?: 'pressed' | 'current';
  /** A decorative picture before the words. */
  icon?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  /** A last line under the description (a sample of the font, a preview). */
  detail?: ReactNode;
  /** What follows the words (a spinner, a preview). */
  trail?: ReactNode;
  /** A full-width last row, pushed to the card's foot so the feet of a grid row line up. */
  footer?: ReactNode;
  /**
   * The ground the card stands on, alternating with its parent's (design guide › Grounds
   * alternate): `nested` (the page's ground) for a card inside a card, the default since the
   * settings sections are cards; `primary` (the card's ground) for one on the page's ground.
   */
  surface?: 'nested' | 'primary';
}

/**
 * The edge and the ground of a choice, chosen or not, drawn the same by the card and by what
 * says a choice as it does (the guided tour's tiles).
 *
 * A chosen one wears the accent's wash over the CARD's ground, never over whatever stands
 * behind it. A wash alone takes the colour of its backdrop: on the page's ground it is darker
 * than on a card, and the grey of a description fell under the contrast a small text needs
 * (axe, light theme, a chosen card on the page's ground: 4.28 for 4.5). Inside a card the two
 * are the same pixels.
 *
 * @param selected - Whether this is the choice.
 * @param surface - The ground an unchosen one takes: the page's inside a card (`nested`), the
 *   card's on the page (`primary`).
 * @returns The classes of its edge and ground.
 */
export function choiceGround(selected: boolean | undefined, surface: 'nested' | 'primary'): string {
  if (selected) return 'border-primary bg-card bg-linear-to-br from-primary/10 to-primary/10';
  return cn(
    'border-border hover:border-primary/40 hover:bg-accent/40',
    surface === 'primary' ? 'bg-card' : 'bg-background'
  );
}

/** What a chosen card IS for assistive technology: a pressed toggle or the current value. */
function choiceAria(
  announce: 'pressed' | 'current',
  selected: boolean | undefined,
  given: Pick<OptionCardProps, 'aria-pressed' | 'aria-current'>
): Pick<OptionCardProps, 'aria-pressed' | 'aria-current'> {
  if (announce === 'current') {
    return { 'aria-current': selected ? 'true' : given['aria-current'] };
  }
  return { 'aria-pressed': selected ?? given['aria-pressed'] };
}

/** The card's words. A space between the parts: they are spans, and a name read from spans
 * would glue the title to its description (« FrançaisFrench »). */
function CardWords({
  title,
  description,
  detail,
}: Pick<OptionCardProps, 'title' | 'description' | 'detail'>) {
  return (
    <span className="min-w-0 flex-1">
      <span className="block text-sm font-medium text-foreground">{title}</span>
      {description ? (
        <>
          {' '}
          <span className="mt-0.5 block text-xs text-muted-foreground">{description}</span>
        </>
      ) : null}
      {detail ? (
        <>
          {' '}
          <span className="mt-1 block">{detail}</span>
        </>
      ) : null}
    </span>
  );
}

/**
 * The check a chosen option wears, so the choice is never a colour alone: at the end of an
 * `OptionCard`, in the corner of a choice tile (the display mode, the icon style).
 */
export function ChoiceMark({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        'mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground',
        className
      )}
      aria-hidden="true"
    >
      <MonochromeIcons>
        <Check className="size-3" strokeWidth={3} />
      </MonochromeIcons>
    </span>
  );
}

export const OptionCard = forwardRef<HTMLButtonElement, OptionCardProps>(function OptionCard(
  {
    selected,
    announce = 'pressed',
    icon,
    title,
    description,
    detail,
    trail,
    footer,
    surface = 'nested',
    className,
    type = 'button',
    ...rest
  },
  ref
) {
  return (
    <button
      ref={ref}
      type={type}
      {...rest}
      {...choiceAria(announce, selected, rest)}
      className={cn(
        'flex w-full min-w-0 flex-col gap-3 rounded-lg border p-3 text-left transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        // `aria-disabled` is a list saving its choice (the click's guard holds it): the
        // cursor says so, the cards stay as they are. `disabled` is a card one cannot pick.
        'disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-wait',
        choiceGround(selected, surface),
        className
      )}
    >
      <span className="flex w-full min-w-0 items-start gap-3">
        {icon ? (
          <span
            className="mt-0.5 flex shrink-0 items-center text-primary [&_svg]:size-5"
            aria-hidden="true"
          >
            {icon}
          </span>
        ) : null}
        <CardWords title={title} description={description} detail={detail} />
        {trail}
        {selected ? <ChoiceMark /> : null}
      </span>
      {footer ? (
        <>
          {' '}
          <span className="mt-auto block w-full">{footer}</span>
        </>
      ) : null}
    </button>
  );
});
