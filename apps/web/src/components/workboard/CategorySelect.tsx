'use client';
/**
 * Where a ticket is filed, as a control (ADR-276).
 *
 * The third vocabulary of the board's one list (`GlyphSelect`), beside the
 * column and the holder: where a card cannot be dragged into another lane — a
 * phone, the detail panel, the creation form — this list is how a ticket is
 * filed. Its items are the lane of what is filed nowhere — under the name the
 * board gives it —, the reader's OWN categories, and — where the caller offers
 * them — the two built-in lanes: a ticket may only be filed under a category
 * of its owner, so somebody else's lane is never offered — the server would
 * refuse it.
 *
 * The value is a lane's KEY (`lanes.laneKey`): `unfiled`, a category's id, or
 * a built-in lane's own value — what the board itself names a lane by.
 */
import { useTranslation } from 'react-i18next';

import { GlyphSelect } from '@/components/workboard/GlyphSelect';
import { laneIcon } from '@/lib/workboard/icons';
import { UNFILED_LANE, unfiledLabel } from '@/lib/workboard/lanes';
import type { CategoryOption, FeedbackLane } from '@/types/workboard';

/** A lane's mark on an item of the list, at the size of the line it sits on. */
const GLYPH = 'h-3.5 w-3.5 shrink-0 text-primary';

export interface CategorySelectProps {
  /** The key of the lane the ticket is filed in (`laneKey`). */
  value: string;
  /** The reader's own categories, in their order. */
  categories: readonly CategoryOption[];
  /**
   * The built-in lanes offered after the categories. A ticket filed in one is
   * held by the administration: a caller offering them says so beside the list.
   */
  feedbackLanes?: readonly FeedbackLane[];
  /** The accessible name — a card in a list needs to say WHICH ticket. */
  label: string;
  /** The chosen lane, by its key. */
  onChange: (lane: string) => void;
  disabled?: boolean;
  className?: string;
  /** Visually hide the label; it stays in the accessibility tree. */
  hideLabel?: boolean;
  /** The family's glyph, drawn in the visible label. */
  labelGlyph?: React.ReactNode;
  id?: string;
  /** The keyboard's mark on a list a re-read moves (`GlyphSelect`). */
  focusKey?: string;
}

export function CategorySelect({
  value,
  categories,
  feedbackLanes = [],
  label,
  onChange,
  disabled,
  className,
  hideLabel = true,
  labelGlyph,
  id,
  focusKey,
}: CategorySelectProps) {
  const { t } = useTranslation();
  const items = [
    {
      value: UNFILED_LANE,
      glyph: laneIcon('unfiled', GLYPH),
      // The lane's own name on the board: « to categorize » for a reader
      // who has a category, « tickets » otherwise.
      text: unfiledLabel(t, categories.length > 0),
    },
    ...categories.map(category => ({
      value: category.id,
      glyph: laneIcon('category', GLYPH),
      text: category.name,
    })),
    ...feedbackLanes.map(lane => ({
      value: lane,
      glyph: laneIcon(lane, GLYPH),
      text: t(`workboard.lanes.${lane}`),
    })),
  ];
  // A lane the list does not offer — a category deleted a moment ago — reads
  // as the unfiled one, which is where the server is about to put the ticket.
  const selected = items.some(item => item.value === value) ? value : UNFILED_LANE;
  return (
    <GlyphSelect
      id={id}
      focusKey={focusKey}
      label={label}
      labelGlyph={labelGlyph}
      hideLabel={hideLabel}
      value={selected}
      items={items}
      disabled={disabled}
      className={className}
      onChange={onChange}
    />
  );
}
