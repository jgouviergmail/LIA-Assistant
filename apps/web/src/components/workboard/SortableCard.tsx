'use client';
/**
 * A card of the board that can be picked up (ADR-276).
 *
 * The WHOLE card is sortable inside its cell, so a pointer has something to
 * grab and the keyboard a thing to move. Below `lg` nothing drags: a cell draws
 * the plain card there, and a finger on it opens the ticket.
 */
import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';

import { TicketCard, type TicketCardProps } from '@/components/workboard/TicketCard';
import { cn } from '@/lib/utils';
import type { TicketRow } from '@/types/workboard';

/** What every card of the board is handed, whatever cell draws it. */
export type CardHandlers = Pick<
  TicketCardProps,
  | 'loaded'
  | 'total'
  | 'waitingOn'
  | 'meId'
  | 'peers'
  | 'authors'
  | 'lng'
  | 'onOpen'
  | 'onFollowChange'
  | 'onDelete'
  | 'onStatusChange'
  | 'onAssigneeChange'
  | 'categories'
  | 'onFile'
>;

/**
 * A card that can be picked up, dragged and dropped by pointer or keyboard.
 *
 * `closed` says the card sits in a lane the dragged ticket may not enter: it
 * must not be a drop target either, or the card in the air would settle on a
 * place the server refuses.
 */
export function SortableCard({
  ticket,
  closed = false,
  ...rest
}: { ticket: TicketRow; closed?: boolean } & CardHandlers & Pick<TicketCardProps, 'ground'>) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: ticket.id,
    disabled: { droppable: closed },
    // A GROUP that can be picked up, never a `button`: the whole card is the
    // handle, and it holds the control that opens the ticket and the one that
    // opens its menu. A button hides its content from assistive technology
    // (axe `nested-interactive`, measured in a browser 2026-11-11), so a
    // screen-reader user could pick the card up and never open it.
    attributes: { role: 'group' },
  });
  return (
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn(isDragging && 'opacity-50')}
    >
      <TicketCard ticket={ticket} dragHandle={{ ...attributes, ...listeners }} {...rest} />
    </li>
  );
}
