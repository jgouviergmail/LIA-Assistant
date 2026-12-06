'use client';

/**
 * RelationAvatar — a relationship's face in the personal CRM.
 *
 * The contact's photo when the person's address book holds one (owner request 2026-12-05): asked
 * once the avatar is on screen, through the API (`useRelationPhoto`), never before — a long list
 * asks only for the faces it shows. Until it arrives, and for everyone without one, up to two
 * initials on a tint derived stably from the name: the same person keeps the same colour across
 * visits and surfaces. Decorative either way (the name is always rendered next to it). A square
 * with rounded corners, never a circle, as every contact's face (owner, 2026-12-05).
 */

import { useEffect, useRef, useState, type RefObject } from 'react';

import { useRelationPhoto } from '@/hooks/useRelations';
import { cn } from '@/lib/utils';

/**
 * Charter-friendly tint pairs (bg wash + readable text, both themes).
 *
 * Light-mode text is `-800`, not `-700`: measured on the production bundle,
 * emerald/amber/teal at `-700` land on 4.31 / 4.18 / 4.33:1 over their own
 * wash — under the 4.5:1 AA floor. One uniform rule beats three per-hue
 * exceptions, and the avatar's initials are read by anyone with low vision
 * even though the element is decorative for screen readers.
 */
const TINTS = [
  'bg-primary/15 text-primary',
  'bg-sky-500/15 text-sky-800 dark:text-sky-300',
  'bg-emerald-500/15 text-emerald-800 dark:text-emerald-300',
  'bg-amber-500/15 text-amber-800 dark:text-amber-300',
  'bg-violet-500/15 text-violet-800 dark:text-violet-300',
  'bg-rose-500/15 text-rose-800 dark:text-rose-300',
  'bg-teal-500/15 text-teal-800 dark:text-teal-300',
  'bg-indigo-500/15 text-indigo-800 dark:text-indigo-300',
] as const;

/** Stable non-negative hash of a display name (accent-insensitive enough). */
function nameHash(name: string): number {
  let hash = 0;
  for (let i = 0; i < name.length; i++) {
    hash = (hash * 31 + name.charCodeAt(i)) | 0;
  }
  return Math.abs(hash);
}

/** Up to two initials: first letters of the first two words. */
export function relationInitials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const letters = words.slice(0, 2).map(word => word[0]?.toUpperCase() ?? '');
  return letters.join('') || '?';
}

/** Whether the element has been on screen once: the photo is asked from then on. */
function useSeen<T extends Element>(): [RefObject<T | null>, boolean] {
  const node = useRef<T>(null);
  // Where the browser cannot tell (an engine without the observer), it is taken as seen.
  const [seen, setSeen] = useState(() => typeof IntersectionObserver === 'undefined');
  useEffect(() => {
    const element = node.current;
    if (seen || !element) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setSeen(true);
        observer.disconnect();
      }
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [seen]);
  return [node, seen];
}

export function RelationAvatar({
  name,
  size = 'md',
  className,
}: {
  name: string;
  /** md = overview card, lg = detail header. */
  size?: 'md' | 'lg';
  className?: string;
}) {
  const [node, seen] = useSeen<HTMLSpanElement>();
  const read = useRelationPhoto(name, seen);
  // A picture the browser cannot draw is no photo: the initials come back, never an empty frame.
  const [broken, setBroken] = useState<string | null>(null);
  const photo = read && read !== broken ? read : null;
  const tint = TINTS[nameHash(name) % TINTS.length];
  return (
    <span
      ref={node}
      aria-hidden="true"
      data-relation-photo={photo ? 'shown' : undefined}
      className={cn(
        'flex shrink-0 select-none items-center justify-center overflow-hidden rounded-lg font-semibold',
        size === 'lg' ? 'h-14 w-14 text-lg' : 'h-10 w-10 text-sm',
        !photo && tint,
        className
      )}
    >
      {photo ? (
        // eslint-disable-next-line @next/next/no-img-element -- a blob of the API's own answer
        <img
          src={photo}
          alt=""
          className="h-full w-full object-cover"
          onError={() => setBroken(photo)}
        />
      ) : (
        relationInitials(name)
      )}
    </span>
  );
}
