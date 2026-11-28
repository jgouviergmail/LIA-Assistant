import type {
  TrainingAttempt,
  TrainingSavedOutcome,
  TrainingSelectedWords,
} from '@/types/training';

export type SelectionWord = 'overall_assessment' | 'wording' | 'next_goal' | 'notes';
export interface SelectionDraft {
  observations: Array<{
    criterion: string;
    originalQuote: string;
    quote: string;
    comment: string;
    selected: boolean;
    keepQuote: boolean;
  }>;
  words: Record<SelectionWord, { selected: boolean; text: string }>;
}

/** All adoption is explicit. Opening the form alone selects nothing. */
export function selectionFromAttempt(attempt: TrainingAttempt, quoteLimit: number): SelectionDraft {
  const feedback = attempt.feedback.at(-1)?.feedback;
  return {
    observations: (feedback?.observations ?? []).map(item => ({
      criterion: item.criterion,
      originalQuote: item.quote,
      quote: item.quote.slice(0, quoteLimit),
      comment: item.comment,
      selected: false,
      keepQuote: false,
    })),
    words: {
      overall_assessment: { selected: false, text: feedback?.overall_assessment ?? '' },
      wording: { selected: false, text: feedback?.alternative ?? '' },
      next_goal: { selected: false, text: feedback?.next_goal ?? '' },
      notes: { selected: false, text: attempt.notes },
    },
  };
}

export function selectionFromSaved(saved: TrainingSavedOutcome): SelectionDraft {
  return {
    observations: saved.content.observations.map(item => ({
      criterion: item.criterion,
      originalQuote: item.quote ?? '',
      quote: item.quote ?? '',
      comment: item.comment,
      selected: true,
      keepQuote: !!item.quote,
    })),
    words: {
      overall_assessment: {
        selected: !!saved.content.overall_assessment,
        text: saved.content.overall_assessment,
      },
      wording: { selected: !!saved.content.wording, text: saved.content.wording },
      next_goal: { selected: !!saved.content.next_goal, text: saved.content.next_goal },
      notes: { selected: !!saved.content.notes, text: saved.content.notes },
    },
  };
}

export function selectedWords(draft: SelectionDraft): TrainingSelectedWords {
  const word = (key: SelectionWord) =>
    draft.words[key].selected ? draft.words[key].text.trim() : '';
  return {
    observations: draft.observations.flatMap((item, index) =>
      item.selected
        ? [
            {
              index,
              comment: item.comment.trim(),
              quote: item.keepQuote ? item.quote.trim() : null,
            },
          ]
        : []
    ),
    overall_assessment: word('overall_assessment'),
    wording: word('wording'),
    next_goal: word('next_goal'),
    notes: word('notes'),
  };
}

export function selectionIsValid(draft: SelectionDraft): boolean {
  const words = selectedWords(draft);
  return (
    !!(
      words.observations.length ||
      words.overall_assessment ||
      words.wording ||
      words.next_goal ||
      words.notes
    ) &&
    draft.observations.every(
      item =>
        !item.selected ||
        (!!item.comment.trim() &&
          (!item.keepQuote ||
            (!!item.quote.trim() && item.originalQuote.includes(item.quote.trim()))))
    )
  );
}
