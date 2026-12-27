'use client';

/**
 * One personality among those a person picks from, and which one is theirs.
 *
 * Shared by the settings (`PersonalitySettings`) and by the guided tour
 * (`components/onboarding/steps/ToneStep.tsx`): the card a newcomer is shown is
 * the card the settings draw, and both read « which one is chosen » by the same
 * rule.
 */
import { useId, useState } from 'react';

import { AnimatedEmoji } from '@/components/ui/animated-emoji';
import { LoadingSpinner } from '@/components/ui/loading-spinner';
import { OptionCard, type OptionCardProps } from '@/components/ui/option-card';
import type { PersonalityListItem } from '@/types/personality';

export interface StyleChoiceProps {
  personality: PersonalityListItem;
  selected: boolean;
  /** Another choice is being saved: the card refuses, and keeps the keyboard. */
  blocked: boolean;
  /** This choice is the one being saved. */
  pending: boolean;
  /** What marks the instance's default; left out, the card does not say which one it is. */
  defaultLabel?: string;
  /**
   * Keeps, on a card that is not chosen, the room the check takes on the chosen one: its words
   * then break the same way either side of a choice, and choosing moves no line of the grid.
   */
  steady?: boolean;
  /** The ground the card alternates with: the settings draw it inside a card, the tour on the page. */
  surface?: OptionCardProps['surface'];
  onSelect: (id: string) => void;
}

export function StyleChoice({
  personality,
  selected,
  blocked,
  pending,
  defaultLabel,
  steady = false,
  surface,
  onSelect,
}: StyleChoiceProps) {
  const id = useId();
  const [active, setActive] = useState(false);
  return (
    <OptionCard
      aria-label={personality.title}
      aria-describedby={id}
      selected={selected}
      surface={surface}
      aria-disabled={blocked}
      aria-busy={pending || undefined}
      onClick={() => {
        if (!blocked) onSelect(personality.id);
      }}
      onMouseEnter={() => setActive(true)}
      onMouseLeave={() => setActive(false)}
      onFocus={() => setActive(true)}
      onBlur={() => setActive(false)}
      className="min-h-20 [overflow-wrap:anywhere] motion-reduce:transition-none"
      icon={
        <span className="flex size-10 items-center justify-center rounded-xl bg-primary/8">
          {pending ? (
            <LoadingSpinner />
          ) : (
            <AnimatedEmoji
              glyph={personality.emoji}
              animate={active}
              imgClassName="size-7 object-contain"
              spanClassName="text-2xl"
            />
          )}
        </span>
      }
      title={personality.title}
      // The size of the card's own check (`ChoiceMark`).
      trail={steady && !selected ? <span className="size-5 shrink-0" aria-hidden="true" /> : null}
      description={
        <span id={id} className="whitespace-pre-wrap">
          {personality.description}
        </span>
      }
      detail={
        defaultLabel && personality.is_default ? (
          <span className="text-xs text-muted-foreground">{defaultLabel}</span>
        ) : undefined
      }
    />
  );
}

/**
 * The personality in force: the one the server resolved, else the one the account names,
 * else, for an account that named none, the instance's default.
 *
 * @param personalities - The catalogue the person picks from.
 * @param current - The personality the server says is in force, when it said.
 * @param currentId - The personality the account chose, or null when it chose none.
 * @returns The personality to show as chosen, or undefined when none can be told.
 */
export function selectedStyle(
  personalities: readonly PersonalityListItem[],
  current: PersonalityListItem | null,
  currentId: string | null
): PersonalityListItem | undefined {
  return (
    current ??
    personalities.find(personality => personality.id === currentId) ??
    (currentId === null ? personalities.find(personality => personality.is_default) : undefined)
  );
}
