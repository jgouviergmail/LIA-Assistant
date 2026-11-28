/**
 * The Language Quarter's contracts (ADR-396): learner profiles, the catalogue and the quarter's
 * cast, a session's profile, card, notes, help and debrief, exercise sets, the notebook, its
 * reviews and progress. Every language code is the API's (`zh-CN`), never the interface's (`zh`).
 */
import type { PracticeLanguage, TrainingExchangeLanguage } from './training';

export type CefrLevel = 'A1' | 'A2' | 'B1' | 'B2' | 'C1' | 'C2';
export type LanguageActivity = 'situation' | 'custom' | 'encounter' | 'review' | 'drill';
export type CorrectionMode = 'after' | 'inline';
export type HelpKind = 'hint' | 'translate' | 'ask';

/** One language the person learns, at the level they declared. */
export interface LanguageLearner {
  language: PracticeLanguage;
  level: CefrLevel;
  explanation_language: TrainingExchangeLanguage;
  variant: string;
  goals: string;
  revision: number;
  created_at: string;
  practised_at: string | null;
}
export interface LanguageLearners {
  learners: LanguageLearner[];
  goals_chars: number;
}
export interface LearnerProfileRequest {
  level: CefrLevel;
  explanation_language: TrainingExchangeLanguage;
  variant: string | null;
  goals: string;
  revision: number | null;
}

export type VenueId =
  | 'station'
  | 'cafe'
  | 'bakery'
  | 'pharmacy'
  | 'pub'
  | 'bookshop'
  | 'tapas'
  | 'market'
  | 'trattoria'
  | 'boutique'
  | 'hotel'
  | 'teahouse'
  | 'noodles'
  | 'post_office'
  | 'tourist_office'
  | 'clinic'
  | 'agency'
  | 'coworking';
export type VenueCulture =
  | 'civic'
  | 'italian'
  | 'german'
  | 'english'
  | 'spanish'
  | 'french'
  | 'chinese';
export type SituationTheme =
  | 'transport'
  | 'food'
  | 'shopping'
  | 'health'
  | 'social'
  | 'leisure'
  | 'culture'
  | 'accommodation'
  | 'services'
  | 'directions'
  | 'housing'
  | 'work';
export type ResidentId =
  | 'painter'
  | 'retiree'
  | 'student'
  | 'musician'
  | 'dog_walker'
  | 'chess_player'
  | 'tourist'
  | 'neighbour';
export interface SituationEntry {
  id: string;
  theme: SituationTheme;
  level: CefrLevel;
}
export interface VenueEntry {
  id: VenueId;
  culture: VenueCulture;
  situations: SituationEntry[];
}
/** Identities and levels only: every title is translated by the interface. */
export interface LanguageCatalog {
  languages: PracticeLanguage[];
  levels: CefrLevel[];
  variants: Record<PracticeLanguage, string[]>;
  venues: VenueEntry[];
  residents: ResidentId[];
}
export interface CastMember {
  id: string;
  name: string;
  greeting: string;
}
/** A resident of the square: a character, and what they do in the quarter. */
export interface QuarterResident extends CastMember {
  role: ResidentId;
}
export interface QuarterVenue {
  id: VenueId;
  sign: string;
  keeper: CastMember;
}
/** The quarter as it speaks one practised language. */
export interface QuarterView {
  language: PracticeLanguage;
  venues: QuarterVenue[];
  residents: QuarterResident[];
}

export interface CustomSituation {
  setting: string;
  objective: string;
}
export interface ReviewTarget {
  entry_id: string;
  term: string;
  gloss: string;
}
/** What a language session practises, frozen at its preparation. */
export interface ImmersionProfile {
  language: PracticeLanguage;
  variant: string;
  level: CefrLevel;
  explanation: TrainingExchangeLanguage;
  activity: LanguageActivity;
  situation: string | null;
  custom: CustomSituation | null;
  npc: string | null;
  corrections: CorrectionMode;
  review_targets: ReviewTarget[];
  focus: string;
  goals: string;
}

export interface CardVocabulary {
  term: string;
  gloss: string;
  kind: 'word' | 'expression';
}
/** The pre-task as the learner reads it; the partner's private brief never reaches the browser. */
export interface SituationCardView {
  partner_name: string;
  partner_role: string;
  setting: string;
  objectives: string[];
  vocabulary: CardVocabulary[];
  culture: string[];
  starter: string;
}
/** A discreet correction of one learner turn, shown under it. */
export interface InlineNote {
  evidence_id: string;
  quote: string;
  correction: string;
  explanation: string;
}
export interface LanguageHelpRequest {
  kind: HelpKind;
  question?: string;
}
export interface LanguageHelpRecord {
  execution_id: string;
  kind: HelpKind;
  question: string;
  answer: string;
  examples: string[];
}

export type DebriefVerdict = 'met' | 'partial' | 'unresolved' | 'no_evidence';
export type CorrectionCategory =
  | 'grammar'
  | 'conjugation'
  | 'agreement'
  | 'article'
  | 'preposition'
  | 'word_order'
  | 'vocabulary'
  | 'idiom'
  | 'register'
  | 'spelling';
export type Challenge = 'too_easy' | 'right' | 'too_hard';
export interface DebriefObjective {
  index: number;
  verdict: DebriefVerdict;
  evidence_id: string | null;
  quote: string;
  comment: string;
}
export interface DebriefQuote {
  evidence_id: string;
  quote: string;
  comment: string;
}
export interface DebriefCorrection {
  evidence_id: string;
  quote: string;
  corrected: string;
  explanation: string;
  category: CorrectionCategory;
  severity: 'blocking' | 'minor';
}
export interface DebriefUpgrade {
  evidence_id: string;
  quote: string;
  better: string;
  why: string;
}
export type NotebookKind = 'word' | 'expression' | 'grammar' | 'culture';
export interface DebriefVocabulary {
  term: string;
  gloss: string;
  kind: NotebookKind;
  example: string;
  note: string;
}
export interface DebriefReuse {
  entry_id: string;
  verdict: 'correct' | 'attempted' | 'not_used';
  evidence_id: string | null;
  quote: string;
}
export interface GrammarFocus {
  title: string;
  explanation: string;
  examples: string[];
}
export interface LanguageDebrief {
  summary: string;
  objectives: DebriefObjective[];
  strengths: DebriefQuote[];
  corrections: DebriefCorrection[];
  upgrades: DebriefUpgrade[];
  vocabulary: DebriefVocabulary[];
  grammar_focus: GrammarFocus | null;
  culture_note: string;
  reuse: DebriefReuse[];
  next_steps: string[];
  challenge: Challenge;
}
/** A validated debrief and what it kept in the notebook. */
export interface DebriefRecord {
  execution_id: string;
  created_at: string;
  evidence_ids: string[];
  evidence_revision: number;
  debrief: LanguageDebrief;
  added_entry_ids: string[];
  existing_entry_ids: string[];
  skipped_entries: number;
  /** The earliest turns the coach could not read (its window); absent when none. */
  omitted_turns?: number;
}

export type DrillKind = 'cloze' | 'choice' | 'reorder' | 'translate';
export interface DrillItem {
  kind: DrillKind;
  prompt: string;
  text: string;
  choices: string[];
  answers: string[];
  explanation: string;
  entry_id: string | null;
}
export interface DrillSet {
  title: string;
  focus: string;
  items: DrillItem[];
}
export type AnswerGrade = 'exact' | 'close' | 'typo' | 'wrong';
export interface DrillAnswer {
  index: number;
  given: string;
  grade: AnswerGrade | 'pending';
  verdict: 'correct' | 'partial' | 'incorrect' | null;
  correction: string;
  explanation: string;
}

export type NotebookStatus = 'new' | 'learning' | 'review' | 'mature' | 'known';
export type NotebookOrigin = 'debrief' | 'card' | 'drill' | 'manual';
export type ReviewMode = 'flashcard' | 'typing' | 'cloze' | 'choice' | 'context' | 'drill';
export interface NotebookEntry {
  id: string;
  language: PracticeLanguage;
  kind: NotebookKind;
  term: string;
  gloss: string;
  example: string;
  note: string;
  origin: NotebookOrigin;
  source_attempt_id: string | null;
  status: NotebookStatus;
  due_at: string;
  last_review_at: string | null;
  reps: number;
  lapses: number;
  revision: number;
  created_at: string;
}
/** What the notebook's doors accept, published with every page (ADR-184). */
export interface NotebookBounds {
  term_chars: number;
  gloss_chars: number;
  example_chars: number;
  note_chars: number;
  entries_max: number;
  page_size: number;
}
export interface NotebookPage {
  items: NotebookEntry[];
  total: number;
  offset: number;
  limit: number;
  bounds: NotebookBounds;
}
/** The words of an entry: the term in the practised language, its meaning, an example, a note. */
export interface EntryWords {
  term: string;
  gloss: string;
  example: string;
  note: string;
}
export interface EntryCreate extends EntryWords {
  language: PracticeLanguage;
  kind: NotebookKind;
}
export interface EntryEdit extends EntryWords {
  kind: NotebookKind;
  revision: number;
}
export interface EntryKnown {
  revision: number;
  known: boolean;
}
export interface EntryRevision {
  revision: number;
}
export interface NotebookBulkErase {
  items: { id: string; revision: number }[];
}
/** Again (1), Hard (2), Good (3) or Easy (4). */
export type ReviewRating = 1 | 2 | 3 | 4;
export interface ReviewRequest {
  command_id: string;
  rating: ReviewRating;
  mode: ReviewMode;
}
export interface ReviewOutcome {
  entry: NotebookEntry;
  replayed: boolean;
}
export interface ReviewQueue {
  language: PracticeLanguage;
  due_total: number;
  new_total: number;
  new_allowance: number;
  items: NotebookEntry[];
}
export interface ProgressView {
  language: PracticeLanguage;
  notebook: {
    total: number;
    by_kind: Partial<Record<NotebookKind, number>>;
    by_status: Partial<Record<NotebookStatus, number>>;
    due_now: number;
  };
  reviews: {
    last_7_days: number;
    last_30_days: number;
    /** Share of the last thirty days' reviews not graded Again; none without reviews. */
    recall_rate_30_days: number | null;
  };
  /** The last weeks of activity, oldest first. */
  weeks: { week_start: string; entries_added: number; reviews: number; sessions: number }[];
  sessions: {
    total: number;
    last_30_days: number;
    by_activity: Record<string, number>;
    objectives_met: number;
    objectives_total: number;
  };
  corrections: {
    recent: Record<string, number>;
    previous: Record<string, number>;
  };
  level: { current: CefrLevel | null; suggestion: 'up' | 'down' | null };
}
