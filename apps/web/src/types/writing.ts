export type WritingFormat = 'txt' | 'md' | 'docx';

export interface WordBlock {
  id: number;
  text: string;
  editable: boolean;
  heading: number | null;
  formatting?: WordFormatting | null;
  styles?: WordStyleSpan[];
  paragraph_formatting?: WordParagraphFormatting | null;
  paragraph_styles?: WordParagraphSpan[];
}

export const WORD_EMPHASES = ['bold', 'italic', 'underline', 'strike'] as const;
export type WordEmphasis = (typeof WORD_EMPHASES)[number];
export type WordFormatting = Partial<Record<WordEmphasis, boolean | null>> & {
  vertical?: 'baseline' | 'subscript' | 'superscript' | null;
  font_size?: number | null;
  color?: string | null;
  highlight?: 'none' | 'yellow' | 'green' | 'cyan' | 'magenta' | null;
};
export interface WordStyleSpan {
  start: number;
  end: number;
  formatting: WordFormatting;
}
export interface NativeParagraph {
  pictures?: {
    offset: number;
    data_url: string | null;
    width_pt?: number | null;
    height_pt?: number | null;
    alt: string;
  }[];
  /** Text at the time the server resolved the inherited style intervals. */
  sourceText?: string;
  heading?: number | null;
  font_size?: number | null;
  font?: string | null;
  color?: string | null;
  bold?: boolean;
  italic?: boolean;
  before_pt?: number | null;
  after_pt?: number | null;
  line_height?: number | null;
  alignment?: string | null;
  indent_pt?: number;
  hanging_pt?: number;
  marker?: string;
  runs?: WordStyleSpan[];
  tabs?: NativeTabStop[];
  hidden_prefix?: number;
}

export interface NativeTabStop {
  position_pt: number;
  alignment: 'left' | 'right' | 'center' | 'decimal' | 'bar';
  leader: 'none' | 'dot' | 'hyphen' | 'underscore' | 'heavy' | 'middleDot';
}
export interface NativeBorder {
  kind: 'none' | 'single' | 'double' | 'dotted' | 'dashed';
  width_pt: number;
  color: string;
}
export interface NativeCellStyle {
  background?: string | null;
  color?: string | null;
  bold?: boolean | null;
  italic?: boolean | null;
  font_size?: number | null;
  vertical_align?: 'top' | 'center' | 'bottom';
  padding_pt?: readonly [number, number, number, number];
  borders?: Readonly<Record<string, NativeBorder>>;
}
export interface NativeCell {
  column: number;
  column_span: number;
  row_span?: number;
  continuation?: boolean;
  style?: NativeCellStyle;
  children: NativeWordNode[];
}
export interface NativeTable {
  kind: 'table';
  columns_pt: number[];
  width_pt?: number | null;
  alignment?: 'left' | 'center' | 'right';
  rows: { header?: boolean; min_height_pt?: number | null; cells: NativeCell[] }[];
}
export type NativeWordNode = { kind: 'paragraph'; id: number } | NativeTable;
export interface NativeWordPresentation {
  pictureLabels?: { image: string; unavailable: string };
  paragraphs: readonly NativeParagraph[];
  structure?: readonly NativeWordNode[];
}
export interface WordParagraphFormatting {
  alignment?: 'left' | 'center' | 'right' | 'both' | null;
  heading?: number | null;
  list_kind?: 'none' | 'bullet' | 'decimal' | null;
  line_spacing?: number | null;
}
export interface WordParagraphSpan {
  start: number;
  end: number;
  formatting: WordParagraphFormatting;
}

export interface WordEdit {
  id: number;
  text: string;
  formatting?: WordFormatting;
  styles?: WordStyleSpan[];
  paragraph_formatting?: WordParagraphFormatting | null;
  paragraph_styles?: WordParagraphSpan[];
}

export interface WritingDocument {
  id: string;
  title: string;
  format: WritingFormat;
  revision: number;
  created_at: string;
  updated_at: string;
  archived: boolean;
  has_original: boolean;
}

export interface WritingSnapshot {
  native_editor?: {
    revision: number;
    file_base64?: string;
    anchors: { node_id: string; block_id: number; start: number; end: number }[];
  };
  word_source_revision?: number | null;
  word_insertion_focus?: number | null;
  word_table_cell_limit?: number;
  word_image_byte_limit?: number;
  document: WritingDocument;
  text: string;
  word_blocks?: WordBlock[];
  word_layout?: NativeParagraph[];
  word_structure?: NativeWordNode[];
  word_projection_version?: 1 | 2;
  protected_phrases?: string[];
  protected_phrase_limit?: number;
  protected_phrase_max_chars?: number;
  has_native_revisions?: boolean | null;
}

export interface WritingPage {
  documents: WritingDocument[];
  total: number;
  page_size: number;
}

export interface WritingSave {
  command_id: string;
  expected_revision: number;
  title: string;
  text?: string;
  word_edits?: WordEdit[];
  protected_phrases?: string[];
}

export interface WritingCreate {
  command_id: string;
  title: string;
  format: WritingFormat;
  text?: string;
}

export interface WritingScope {
  block_id?: number;
  end_block_id?: number;
  start?: number;
  end?: number;
}

export const WRITING_OPERATIONS = [
  'custom',
  'complete',
  'rewrite',
  'expand',
  'simplify',
  'translate',
  'shorten',
  'proofread',
  'verify',
  'summarize',
  'outline',
  'contents',
  'introduction',
  'conclusion',
] as const;

export type WritingOperation = (typeof WRITING_OPERATIONS)[number];

export interface WritingSelection {
  blockId?: number;
  endBlockId?: number;
  start: number;
  end: number;
  sectionStart: number;
  sectionEnd: number;
}

export interface WritingAssistCommand {
  command_id: string;
  expected_revision: number;
  operation: WritingOperation;
  scope: WritingScope;
  instructions: string;
  use_web?: boolean;
  research_query?: string;
}

export interface WritingAssistReceipt {
  id: string;
  state: 'running' | 'ready' | 'failed' | 'cancelled' | 'unknown';
  proposal_id: string | null;
  error_code: string | null;
}

export interface WritingAssistAmounts {
  tokens: number;
  cost_eur: string;
}

/** What a request of the workspace produces: a proposal, or a figure of a Word document. */
export type WritingJobKind = 'assist' | 'image' | 'chart';
export type WritingFigureKind = Exclude<WritingJobKind, 'assist'>;

/** The data a chart is drawn from: the selected cells row by row, or the selected words. */
export type WritingFigureSelection = { rows: string[][] } | { text: string };

export interface WritingFigureCommand {
  command_id: string;
  kind: WritingFigureKind;
  description: string;
  selection?: WritingFigureSelection;
}

/** The picture of a finished figure: a generated file of the account. */
export interface WritingFigureFile {
  attachment_id: string;
  mime_type: string;
  alt: string;
}

export interface WritingFigureReceipt {
  id: string;
  kind: WritingFigureKind;
  state: WritingAssistReceipt['state'];
  figure: WritingFigureFile | null;
  error_code: string | null;
}

export interface WritingAssistUsageItem extends WritingAssistReceipt {
  kind: WritingJobKind;
  created_at: string;
  usage: WritingAssistAmounts | null;
  accounting_pending: boolean;
}

export interface WritingAssistUsagePage {
  items: WritingAssistUsageItem[];
  total: number;
  page_size: number;
  measured: number;
  pending: number;
  totals: WritingAssistAmounts;
}

export interface WritingProposal {
  id: string;
  revision: number;
  state: 'pending' | 'accepted' | 'rejected';
  stale: boolean;
  created_at: string;
  applied_revision: number | null;
  summary: {
    note: string;
    partial: boolean;
    source_status: { web: WritingSourceState; knowledge: WritingSourceState };
    sources: Array<{ key: string; title: string; url: string | null }>;
    has_changes: boolean;
  };
}

/** A proposal as the reader shows it: the two texts, or the Word package with its revisions. */
export interface WritingProposalReview {
  /** The proposal this material shows: never paired with another one's. */
  proposal_id: string;
  /** The largest acceptance request the server admits, every package together. */
  upload_max_bytes: number;
  format: WritingFormat;
  initial: string | null;
  final: string | null;
  native: { revision: number; file_base64?: string } | null;
  revision_ids: string[];
  revision_author: string | null;
  revision_date: string | null;
  pending_word_revisions: boolean;
}

export type WritingSourceState = 'not_requested' | 'used' | 'empty' | 'disabled' | 'unavailable';

export interface WritingExportReceipt {
  id: string;
  revision: number;
  destination: 'knowledge' | 'drive';
  state: 'running' | 'saved' | 'failed' | 'unknown';
  remote_id: string | null;
  indexing: string | null;
}

export interface WritingRevision {
  number: number;
  kind: 'create' | 'import' | 'edit' | 'restore' | 'review' | 'archive';
  created_at: string;
  restored_from: number | null;
}

export interface WritingHistoryPage {
  revisions: WritingRevision[];
  total: number;
  page_size: number;
}
