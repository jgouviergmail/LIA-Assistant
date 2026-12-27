'use client';

/**
 * The duel's living part: one contender at a time, chosen by its real logo, LIA's six answers
 * beside its own, and the pages they come from. Every word is read by the server section and
 * handed here.
 */

import { type ReactNode, useState } from 'react';

import { cn } from '@/lib/utils';

import type { DuelContender, DuelQuestion } from './home-duel-data';

export interface DuelColumn {
  id: DuelContender;
  name: string;
  /** Its real logo, drawn by the server section (the comparison's mark chip). */
  mark: ReactNode;
  answers: Record<DuelQuestion, string>;
  /** Each source as its link text (host and path) and its address. */
  sources: readonly { label: string; href: string }[];
}

interface HomeDuelProps {
  questions: readonly { id: DuelQuestion; label: string }[];
  lia: Record<DuelQuestion, string>;
  /** LIA's mark, drawn by the server section. */
  liaMark: ReactNode;
  contenders: readonly DuelColumn[];
  labels: { chooser: string; question: string; sources: string };
}

export function HomeDuel({ questions, lia, liaMark, contenders, labels }: HomeDuelProps) {
  const [chosen, setChosen] = useState<DuelContender>(contenders[0]?.id ?? 'openclaw');
  const contender = contenders.find(column => column.id === chosen) ?? contenders[0];
  if (!contender) return null;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col items-center gap-3">
        <p className="text-sm font-medium text-muted-foreground">{labels.chooser}</p>
        <div className="flex flex-wrap justify-center gap-2">
          {contenders.map(column => {
            const pressed = column.id === chosen;
            return (
              <button
                key={column.id}
                type="button"
                aria-pressed={pressed}
                onClick={() => setChosen(column.id)}
                className={cn(
                  'flex items-center gap-2 rounded-lg border px-3 py-2 text-sm font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  pressed
                    ? 'border-primary bg-primary/10 text-foreground'
                    : 'border-border bg-card/60 text-muted-foreground hover:bg-muted hover:text-foreground'
                )}
              >
                {column.mark}
                {column.name}
              </button>
            );
          })}
        </div>
      </div>

      {/* Three columns from `sm`; below it each question is a card, its two answers stacked
          under their names, so no answer runs down a column a few words wide (seen at 390 px
          on 2026-12-20). The explicit roles keep the table's semantics when its display
          changes on a phone, so the headers still name every cell. */}
      <div className="overflow-hidden rounded-2xl border border-border bg-card/70">
        <table
          role="table"
          className="w-full border-collapse text-left text-sm max-sm:block sm:table-fixed"
        >
          <thead className="max-sm:sr-only">
            <tr role="row" className="border-b border-border">
              <th
                role="columnheader"
                scope="col"
                className="w-1/3 p-3 font-semibold text-muted-foreground"
              >
                {labels.question}
              </th>
              <th role="columnheader" scope="col" className="p-3">
                <span className="flex items-center gap-2 font-semibold text-foreground">
                  {liaMark}
                  LIA
                </span>
              </th>
              <th role="columnheader" scope="col" className="p-3">
                <span className="flex items-center gap-2 font-semibold text-foreground">
                  {contender.mark}
                  {contender.name}
                </span>
              </th>
            </tr>
          </thead>
          <tbody className="max-sm:block">
            {questions.map(question => (
              <tr
                key={question.id}
                role="row"
                className="border-b border-border align-top last:border-b-0 max-sm:flex max-sm:flex-col max-sm:gap-2 max-sm:p-4"
              >
                <th
                  role="rowheader"
                  scope="row"
                  className="p-3 font-medium text-foreground text-pretty max-sm:p-0"
                >
                  {question.label}
                </th>
                <td
                  role="cell"
                  className="bg-primary/5 p-3 leading-6 text-foreground max-sm:rounded-lg"
                >
                  <span
                    aria-hidden="true"
                    className="mb-1 flex items-center gap-1.5 text-xs font-semibold sm:hidden"
                  >
                    {liaMark}
                    LIA
                  </span>
                  {lia[question.id]}
                </td>
                <td
                  role="cell"
                  className="p-3 leading-6 text-muted-foreground max-sm:px-3 max-sm:py-0"
                >
                  <span
                    aria-hidden="true"
                    className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-foreground sm:hidden"
                  >
                    {contender.mark}
                    {contender.name}
                  </span>
                  {contender.answers[question.id]}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="text-xs leading-5 text-muted-foreground">
        {labels.sources}{' '}
        {contender.sources.map((source, index) => (
          <span key={source.href}>
            {index > 0 && ' · '}
            <a
              href={source.href}
              target="_blank"
              rel="noopener noreferrer"
              className="underline underline-offset-2 hover:text-foreground"
            >
              {source.label}
            </a>
          </span>
        ))}
      </p>
    </div>
  );
}
