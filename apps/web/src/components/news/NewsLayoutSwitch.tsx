'use client';

/**
 * How the feed's list is drawn: square toggles, the drawn one filled. It stands in the page's
 * head, before the way to the settings (owner, 2026-12-02): a choice of the device, made once,
 * beside the other things that set the page up rather than narrow it.
 *
 * The page says which layouts its screen offers (the magazine on a wide one only, owner
 * 2026-12-03): a toggle the window takes away while it holds the keyboard hands it on.
 */

import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { LayoutGrid, LayoutTemplate, List, type LucideIcon } from '@/lib/icons';
import type { NewsLayout } from '@/lib/news/presentation';

const LAYOUT_ICONS: Record<NewsLayout, LucideIcon> = {
  list: List,
  cards: LayoutGrid,
  magazine: LayoutTemplate,
};

function LayoutToggle({
  value,
  pressed,
  onLayout,
}: {
  value: NewsLayout;
  pressed: boolean;
  onLayout: (layout: NewsLayout) => void;
}) {
  const { t } = useTranslation();
  const toggle = useRef<HTMLButtonElement>(null);
  useHandOnLeave(toggle);
  const Icon = LAYOUT_ICONS[value];
  const label = t(`news.layout.${value}`);
  return (
    <Button
      ref={toggle}
      type="button"
      size="icon"
      variant={pressed ? 'default' : 'outline'}
      aria-pressed={pressed}
      aria-label={label}
      title={label}
      onClick={() => onLayout(value)}
    >
      <Icon aria-hidden="true" />
    </Button>
  );
}

export function NewsLayoutSwitch({
  layout,
  layouts,
  onLayout,
}: {
  /** The layout drawn. */
  layout: NewsLayout;
  /** The layouts this screen offers, in their order. */
  layouts: readonly NewsLayout[];
  onLayout: (layout: NewsLayout) => void;
}) {
  const { t } = useTranslation();
  return (
    <div role="group" aria-label={t('news.layout.label')} className="flex shrink-0 gap-1">
      {layouts.map(value => (
        <LayoutToggle
          key={value}
          value={value}
          pressed={layout === value}
          onLayout={onLayout}
        />
      ))}
    </div>
  );
}
