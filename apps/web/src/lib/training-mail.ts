import type { TFunction } from 'i18next';
import type { Language } from '@/i18n/settings';
import type {
  TrainingAttempt,
  TrainingEvidence,
  TrainingFeedback,
  TrainingSavedOutcome,
} from '@/types/training';
import { formatDate } from './format';
import { liveEvidenceLabel } from './training-evidence-view';
import { textToHtml } from './workbench/mail-compose';

export type TrainingMailSource =
  | { kind: 'attempt'; value: TrainingAttempt; timezone: string }
  | { kind: 'saved'; value: TrainingSavedOutcome };

const sectionTitles = {
  exercise: 'theatre.exercise_details',
  exchange: 'theatre.mail.simulated_exchange',
  overall_assessment: 'theatre.review_details.overall_assessment',
  observations: 'theatre.review_details.observations',
  wording: 'theatre.saved.wording',
  next_goal: 'theatre.saved.next_goal',
  previous_reviews: 'theatre.review_details.previous_reviews',
  research: 'theatre.research.results',
  notes: 'theatre.saved.notes',
} as const;

interface MailWords {
  text: string;
  html: string;
}

export interface TrainingMailSection extends MailWords {
  id: keyof typeof sectionTitles;
  title: string;
}

export interface TrainingMailPreview {
  kind: TrainingMailSource['kind'];
  id: string;
  revision: number;
  sections: TrainingMailSection[];
  report: string;
  reportHtml: string;
}

const paragraphs = (blocks: readonly string[]) => blocks.filter(Boolean).join('\n\n');

const paragraphBreak = /\n(?:[^\S\n]*\n)+/;

function proseHtml(text: string, prefix = ''): string {
  const blocks = text.trim().split(paragraphBreak);
  return blocks
    .map((block, index) => {
      const label = index === 0 ? prefix : '';
      const words = [label, textToHtml(block)].filter(Boolean).join('<br>');
      return words ? `<p>${words}</p>` : '';
    })
    .join('');
}

function sections(
  content: Partial<Record<TrainingMailSection['id'], string | MailWords>>,
  t: TFunction
): TrainingMailSection[] {
  return (Object.keys(sectionTitles) as TrainingMailSection['id'][]).flatMap(id => {
    const part = content[id];
    if (part === undefined) return [];
    const text = (typeof part === 'string' ? part : part.text).trim();
    if (!text) return [];
    const html = typeof part === 'string' ? proseHtml(text) : part.html;
    return [{ id, title: t(sectionTitles[id]), text, html }];
  });
}

const titled = ({ title, text }: TrainingMailSection) => `${title}\n${text}`;

/** The proposed words and next goal can still be copied on their own. */
export function mailSectionText(section: TrainingMailSection): string {
  return section.id === 'wording' || section.id === 'next_goal' ? section.text : titled(section);
}

type ReviewWords = Pick<
  TrainingSavedOutcome['content'],
  'observations' | 'overall_assessment' | 'wording' | 'next_goal'
>;

function reviewContent(words: ReviewWords, t: TFunction) {
  return {
    overall_assessment: words.overall_assessment,
    observations: paragraphs(
      words.observations.map(item =>
        [
          `• ${t(`theatre.criteria.${item.criterion}`)}`,
          item.quote ? t('theatre.mail.quoted_words', { quote: item.quote }) : '',
          item.comment,
        ]
          .filter(Boolean)
          .join('\n')
      )
    ),
    wording: words.wording,
    next_goal: words.next_goal,
  };
}

function feedbackContent({ feedback }: TrainingFeedback, t: TFunction) {
  return reviewContent(
    {
      observations: feedback.observations,
      overall_assessment: feedback.overall_assessment ?? '',
      wording: feedback.alternative,
      next_goal: feedback.next_goal,
    },
    t
  );
}

function exerciseText(attempt: TrainingAttempt, t: TFunction): string {
  const { preparation } = attempt;
  const situation =
    preparation.scenario === 'custom'
      ? preparation.situation
      : t(`theatre.scenarios.${preparation.scenario}`);
  const setting = (label: string, value: string) =>
    value.trim() ? t('theatre.mail.named_value', { label, value }) : '';
  return [
    setting(t('theatre.mail.goal'), preparation.goal),
    setting(t('theatre.scenario'), situation),
    setting(t('theatre.context_title'), preparation.context),
    setting(t('theatre.resistance'), t(`theatre.resistances.${preparation.resistance}`)),
    setting(t('theatre.mail.first_speaker'), t(`theatre.openers.${preparation.opener}`)),
    setting(
      t('theatre.modality'),
      t(attempt.modality === 'live' ? 'theatre.live.title' : 'theatre.written')
    ),
  ]
    .filter(Boolean)
    .join('\n');
}

function exchangeWords(evidence: TrainingEvidence[], t: TFunction): MailWords {
  const turns = evidence.map(piece => {
    const speaker = t(`theatre.speakers.${piece.speaker}`);
    const extent = liveEvidenceLabel(piece, t);
    const label = [speaker, extent].filter(Boolean).join(' · ');
    const formatted = [`<strong>${textToHtml(speaker)}</strong>`, textToHtml(extent ?? '')]
      .filter(Boolean)
      .join(' · ');
    return {
      text: [label, piece.text].filter(Boolean).join('\n'),
      html: proseHtml(piece.text, formatted),
    };
  });
  return {
    text: paragraphs(turns.map(turn => turn.text)),
    html: turns.map(turn => turn.html).join(''),
  };
}

function researchText(records: TrainingAttempt['research'], t: TFunction): string {
  return paragraphs(
    records.map(record =>
      paragraphs([
        [
          t(`theatre.research.${record.purpose}`),
          t(`theatre.research.status.${record.status}`),
        ].join(' · '),
        record.query ?? '',
        ...record.sources.map(source =>
          [`• ${source.title}`, source.url, source.excerpt].filter(Boolean).join('\n')
        ),
      ])
    )
  );
}

function attemptSections(attempt: TrainingAttempt, lng: Language, timezone: string, t: TFunction) {
  const latest = attempt.feedback.at(-1);
  const previous = attempt.feedback
    .slice(0, -1)
    .toReversed()
    .map(record =>
      paragraphs([
        formatDate(record.created_at, lng, {
          dateStyle: 'medium',
          timeStyle: 'short',
          timeZone: timezone,
        }),
        ...sections(feedbackContent(record, t), t).map(titled),
      ])
    );
  return sections(
    {
      exercise: exerciseText(attempt, t),
      exchange: exchangeWords(attempt.evidence, t),
      ...(latest && feedbackContent(latest, t)),
      previous_reviews: paragraphs(previous),
      research: researchText(attempt.research, t),
      notes: attempt.notes,
    },
    t
  );
}

/** A preview is bound to the exact source revision from which its sections were read. */
export function trainingMailPreview(
  source: TrainingMailSource,
  lng: Language,
  t: TFunction
): TrainingMailPreview {
  const fromAttempt = source.kind === 'attempt';
  const title = fromAttempt ? source.value.preparation.title : source.value.content.title;
  const parts = fromAttempt
    ? attemptSections(source.value, lng, source.timezone, t)
    : sections({ ...reviewContent(source.value.content, t), notes: source.value.content.notes }, t);
  const heading = t(fromAttempt ? 'theatre.mail.report_title' : 'theatre.saved.title');
  return {
    kind: source.kind,
    id: source.value.id,
    revision: source.value.revision,
    sections: parts,
    report: paragraphs([`${heading}\n${title}`, ...parts.map(titled)]),
    reportHtml: [
      `<h1>${textToHtml(heading)}</h1>`,
      `<p><strong>${textToHtml(title)}</strong></p>`,
      ...parts.map(part => `<h2>${textToHtml(part.title)}</h2>${part.html}`),
    ].join(''),
  };
}
