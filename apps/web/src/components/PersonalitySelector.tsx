/**
 * Personality Selector Component
 *
 * Dropdown menu to switch between LLM personalities.
 * Syncs selection to database for persistent preference.
 */

'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Sparkles } from '@/lib/icons';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { AnimatedEmoji } from '@/components/ui/animated-emoji';
import { Button } from '@/components/ui/button';
import { usePersonality } from '@/hooks/usePersonality';
import { logger } from '@/lib/logger';
import { cn } from '@/lib/utils';

const BOX =
  'gap-2 h-11 min-w-11 px-3 max-[380px]:gap-1 max-[380px]:h-9 max-[380px]:min-w-9 max-[380px]:px-2';

/**
 * Personality Selector
 *
 * Displays current personality and allows switching between all active personalities.
 * Updates the user's preference in the database.
 *
 * Args:
 *   className: Added to the trigger's own box (the dashboard header passes its
 *     icon slot).
 */
export function PersonalitySelector({ className }: { className?: string } = {}) {
  const { t } = useTranslation();
  const { personalities, currentPersonality, loading, refreshing, updating, updatePersonality } =
    usePersonality();
  // Animated emoji policy: the current personality in the header is always
  // alive; menu items animate only while hovered/focused (one loop at a time,
  // assets fetched on demand).
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  // The trigger is busy, never disabled, while a choice saves: it keeps the focus the closing
  // menu hands back, and refuses to open again until the choice is kept — a second one would be
  // dropped while the menu closed as if it were taken.
  const [open, setOpen] = useState(false);
  const openWhenFree = (next: boolean) => {
    if (next && updating) return;
    setOpen(next);
  };

  const handlePersonalityChange = async (personalityId: string | null) => {
    if (updating || personalityId === currentPersonality?.id) return;

    try {
      await updatePersonality(personalityId);
      logger.info('Personality updated via header selector', {
        component: 'PersonalitySelector',
        newPersonalityId: personalityId,
      });
    } catch (error) {
      logger.error('Failed to update personality', error as Error, {
        component: 'PersonalitySelector',
        newPersonalityId: personalityId,
      });
    }
  };

  // Show loading state
  if (loading) {
    return (
      <Button
        variant="ghost"
        size="sm"
        className={cn(BOX, className)}
        disabled
        aria-label={t('common.loading')}
        title={t('common.loading')}
      >
        <Sparkles className="h-4 w-4 animate-pulse" />
        <span className="hidden xl:inline">...</span>
      </Button>
    );
  }

  // Get display text
  const displayEmoji = currentPersonality?.emoji || '⚖️';
  const displayTitle = currentPersonality?.title || t('personality.default', 'Normal');

  return (
    <DropdownMenu open={open} onOpenChange={openWhenFree}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="sm"
          className={cn(BOX, className)}
          // Busy, never disabled: the menu hands the focus back to this trigger
          // as it closes on the choice it is saving.
          isLoading={updating}
          // A reload of the catalogue (an administrator saving a style) must
          // announce itself without taking the control away: swapping it for
          // the loading placeholder would blank the header mid-session.
          aria-busy={refreshing}
          // The trigger shows the icon alone at EVERY width (owner rule
          // 2026-09-03: the header carries the personality's glyph, its name
          // lives in the menu), and an emoji is not an accessible name — so the
          // name is carried explicitly and states the current value, and the
          // tooltip says it on hover like every icon of the header (2026-10-31).
          aria-label={t('personality.selector_label', { name: displayTitle })}
          title={t('personality.selector_label', { name: displayTitle })}
        >
          <AnimatedEmoji
            glyph={displayEmoji}
            animate
            imgClassName="w-5 h-5"
            spanClassName="text-base"
          />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        {personalities.map(personality => (
          <DropdownMenuItem
            key={personality.id}
            onClick={() => handlePersonalityChange(personality.id)}
            onMouseEnter={() => setHoveredId(personality.id)}
            onMouseLeave={() => setHoveredId(prev => (prev === personality.id ? null : prev))}
            onFocus={() => setHoveredId(personality.id)}
            onBlur={() => setHoveredId(prev => (prev === personality.id ? null : prev))}
            className={currentPersonality?.id === personality.id ? 'bg-accent' : ''}
          >
            <span className="mr-2 flex w-5 h-5 items-center justify-center">
              <AnimatedEmoji
                glyph={personality.emoji}
                animate={hoveredId === personality.id}
                imgClassName="w-5 h-5"
                spanClassName="text-base"
              />
            </span>
            <div className="flex-1">
              <div className="font-medium">{personality.title}</div>
              <div className="text-xs text-muted-foreground line-clamp-1">
                {personality.description}
              </div>
            </div>
            {currentPersonality?.id === personality.id && (
              <span className="ml-2 text-xs text-muted-foreground">✓</span>
            )}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
