'use client';

/**
 * A line of LIA's, written as the chat writes an answer.
 *
 * Three copies of the same words, each for one reader: the whole line for a
 * screen reader, announced when it changes; the whole line again, unseen, which
 * keeps its room so that nothing moves while it is written; and the letters
 * drawn so far. With reduced motion the line is whole at once.
 *
 * A line may mark spans of itself (the facts of an answer): the mark is drawn in
 * the copy being written, as far as it is written, and in the copy that keeps
 * the room, since a mark is wider than its letters. The copy that is read stays
 * plain words.
 */
import { useEffect, useState, type ReactNode } from 'react';

import { prefersReducedMotion } from '@/lib/utils/motion';

/** Two letters every tick: a line of the tour is written in under a second and a half. */
const TICK_MS = 28;
const LETTERS_PER_TICK = 2;

/** A span of the line, in letters, the end excluded. */
export type TypedMark = readonly [start: number, end: number];

export interface TypedLineProps {
  text: string;
  /** The spans drawn as marks, in the order of the line and without overlap. */
  marks?: readonly TypedMark[];
}

const NO_MARKS: readonly TypedMark[] = [];

/**
 * @param letters - The letters of the line.
 * @param shown - How many of them are drawn.
 * @param marks - The spans drawn as marks.
 * @returns The letters drawn so far, a mark cut where the writing stands.
 */
function drawn(letters: readonly string[], shown: number, marks: readonly TypedMark[]): ReactNode {
  if (marks.length === 0) return letters.slice(0, shown).join('');
  const nodes: ReactNode[] = [];
  let read = 0;
  for (const [start, end] of marks) {
    if (start >= shown) break;
    nodes.push(letters.slice(read, start).join(''));
    nodes.push(
      <mark key={start} className="tour-fact-mark">
        {letters.slice(start, Math.min(end, shown)).join('')}
      </mark>
    );
    read = Math.min(end, shown);
  }
  nodes.push(letters.slice(read, shown).join(''));
  return nodes;
}

export function TypedLine({ text, marks = NO_MARKS }: TypedLineProps) {
  const [reduced] = useState(prefersReducedMotion);
  // Letters, not UTF-16 units: half a character is never drawn.
  const letters = Array.from(text);
  const [state, setState] = useState({ text, shown: reduced ? letters.length : 0 });
  // A new line starts over, decided while rendering.
  const writing = state.text === text ? state : { text, shown: reduced ? letters.length : 0 };
  if (writing !== state) setState(writing);

  const { shown } = writing;
  const done = shown >= letters.length;
  useEffect(() => {
    const total = Array.from(text).length;
    if (reduced || total === 0) return;
    // One clock for the whole line, stopped at its last letter: a slow render skips none.
    let written = 0;
    const timer = setInterval(() => {
      written = Math.min(total, written + LETTERS_PER_TICK);
      setState({ text, shown: written });
      if (written >= total) clearInterval(timer);
    }, TICK_MS);
    return () => clearInterval(timer);
  }, [reduced, text]);

  return (
    <>
      <span className="sr-only" aria-live="polite">
        {text}
      </span>
      <span className="tour-say-ghost" data-tour-ghost aria-hidden="true">
        {drawn(letters, letters.length, marks)}
      </span>
      <span
        className="tour-say-text"
        data-tour-typed
        data-writing={done ? undefined : 'true'}
        aria-hidden="true"
      >
        {drawn(letters, shown, marks)}
      </span>
    </>
  );
}
