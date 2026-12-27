'use client';

/**
 * The hero's living part: BIP, the kicker and the owner's title, whose first line turns
 * through what LIA keeps track of while BIP changes expression with each word.
 *
 * The heading's accessible name is one stable sentence (`a11yTitle`); the turning line is
 * hidden from assistive technology, so nothing is announced every three seconds. A visitor
 * who asked for less motion keeps the first word.
 */

import { useEffect, useState } from 'react';

import type { EyeExpression } from '@/components/eyes/expression-engine';

import { HeroCompanion } from './HeroCompanion';
import styles from './home.module.css';
import { useStillMotion } from './use-still-motion';

/** How long each word stays, in milliseconds. */
export const HERO_WORD_MS = 3_000;

/** One turning word and the expression BIP wears while it shows. */
export interface HeroWord {
  text: string;
  expression: EyeExpression;
}

interface HeroStageProps {
  kicker: string;
  words: readonly HeroWord[];
  /** The two lines that stay: « LIA garde le fil. », « Tu gardes la main. ». */
  lines: readonly [string, string];
  /** The heading as assistive technology reads it, in one sentence. */
  a11yTitle: string;
}

export function HeroStage({ kicker, words, lines, a11yTitle }: HeroStageProps) {
  const still = useStillMotion();
  const [index, setIndex] = useState(0);

  useEffect(() => {
    if (still || words.length < 2) return;
    const timer = window.setInterval(
      () => setIndex(current => (current + 1) % words.length),
      HERO_WORD_MS
    );
    return () => window.clearInterval(timer);
  }, [still, words.length]);

  const shown = still ? 0 : index;
  const word = words[shown] ?? words[0];
  const kickerParts = kicker.split(' · ');

  return (
    <div className="flex flex-col items-center">
      <HeroCompanion expression={word.expression} />
      <p className="cosmos-rise mt-4 text-sm font-semibold uppercase tracking-[0.12em] text-balance text-primary">
        {/* On a phone each part of « … · … » takes its own line, without the dot that would
            otherwise open the second one (seen at 390 px on 2026-12-20). */}
        {kickerParts[0]}
        {kickerParts.slice(1).map(part => (
          <span key={part}>
            <span className="max-sm:hidden"> · </span>
            <span className="max-sm:block">{part}</span>
          </span>
        ))}
      </p>
      <h1 className="cosmos-rise cosmos-hero-title mt-3 text-3xl mobile:text-4xl sm:text-5xl xl:text-6xl font-extrabold tracking-tight leading-[1.08]">
        {/* The three drawn lines are the title's own first children, in this order: while the
            film plays with its sound, they beat in turn (`.cosmos-hero-title > span:nth-child`,
            ADR-330), and a wrapper made them beat as one block, one beat in three (measured
            2026-12-21). Assistive technology reads the sentence after them. */}
        <span
          key={shown}
          data-testid="hero-rotating-word"
          className={`${styles.word} block`}
          aria-hidden="true"
        >
          <span className="cosmos-grad-text">{word.text}</span>
        </span>
        <span aria-hidden="true" className="block">
          {lines[0]}
        </span>
        <span aria-hidden="true" className="block">
          {lines[1]}
        </span>
        <span className="sr-only">{a11yTitle}</span>
      </h1>
    </div>
  );
}
