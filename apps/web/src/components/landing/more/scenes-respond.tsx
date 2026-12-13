/**
 * Scenes of section 02 — "When LIA replies": follow-up chips, a wide bubble
 * taking a phone's whole column, the floating
 * return-to-bottom button, the per-bubble action row, share/export, an image
 * shared with a connection, the
 * one-draft-at-a-time review, the network question a script asks before going
 * out, the four reactions under a discussion LIA opened, the
 * execution-trace backstage, the notice that names a slow MCP server, and what
 * a click asks of LIA from the Tools, with what it cost beside the answer.
 * Timer-driven micro-demos; last phase = resting frame.
 */

'use client';

import {
  BellRing,
  Blocks,
  ChevronDown,
  ArrowDown,
  Bookmark,
  BookmarkCheck,
  Check,
  ChevronRight,
  CirclePause,
  Coins,
  Copy,
  Download,
  FileText,
  Globe,
  Handshake,
  Hourglass,
  Image as ImageIcon,
  Languages,
  Mail,
  MessageCircleHeart,
  Sparkles,
  PenLine,
  Reply,
  Search,
  Send,
  Share2,
  ShieldOff,
  TextSelect,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  User,
  Users,
  Volume2,
  Wrench,
} from '@/lib/icons';

import { AssistStars } from '@/components/selection-assist/AssistStars';
import { cn } from '@/lib/utils';

import {
  Cursor,
  MiniBubble,
  MiniChip,
  MiniComposer,
  MiniToast,
  PhoneFrame,
  SkeletonLine,
  STAGE,
} from './primitives';
import type { SceneComponent, SceneProps } from './scene-types';
import { useLoopedTimeline, type TimelineStep } from './useLoopedTimeline';

type ChipsPhase = 'bubble' | 'chips' | 'hover' | 'picked';
const CHIPS_STEPS: readonly TimelineStep<ChipsPhase>[] = [
  { at: 0, state: 'bubble' },
  { at: 800, state: 'chips' },
  { at: 1800, state: 'hover' },
  { at: 2600, state: 'picked' },
];

function FollowupChipsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(CHIPS_STEPS, { active });
  const chipsIn = phase !== 'bubble';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-2/3" />
      </MiniBubble>
      <div
        className={cn(
          'flex gap-1.5 self-start transition-all duration-300',
          chipsIn ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        <MiniChip pressed={phase === 'hover' || phase === 'picked'}>{labels.chip1}</MiniChip>
        <MiniChip>{labels.chip2}</MiniChip>
      </div>
      <MiniBubble
        side="user"
        className={cn(
          'transition-all duration-300',
          phase === 'picked' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.chip1}
      </MiniBubble>
      <Cursor
        className={cn(
          phase === 'hover' || phase === 'picked'
            ? 'left-[38%] top-[55%] opacity-100'
            : 'left-[70%] top-[80%] opacity-0'
        )}
      />
    </div>
  );
}

type ScrollPhase = 'reading' | 'newmsg' | 'clicked';
const SCROLL_STEPS: readonly TimelineStep<ScrollPhase>[] = [
  { at: 0, state: 'reading' },
  { at: 900, state: 'newmsg' },
  { at: 2300, state: 'clicked' },
];

function ScrollReturnScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(SCROLL_STEPS, { active });
  return (
    <div className={cn(STAGE, 'items-stretch justify-end gap-2 overflow-hidden')}>
      <div
        className={cn(
          'flex flex-col gap-2 transition-transform duration-500 ease-out',
          phase === 'clicked' ? 'translate-y-0' : '-translate-y-8'
        )}
      >
        <MiniBubble side="user" className="self-end">
          <SkeletonLine w="w-12" className="bg-primary/25" />
        </MiniBubble>
        <MiniBubble side="assistant" className="w-2/3 space-y-1.5">
          <SkeletonLine w="w-full" />
          <SkeletonLine w="w-1/2" />
        </MiniBubble>
      </div>
      <span
        className={cn(
          'absolute bottom-3 right-4 flex h-7 w-7 items-center justify-center rounded-full border border-border bg-background shadow-sm transition-all duration-300',
          phase === 'newmsg' ? 'scale-100 opacity-100' : 'scale-75 opacity-0'
        )}
      >
        <ArrowDown className="h-3.5 w-3.5 text-foreground/80" />
        <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-primary" />
      </span>
      <Cursor
        className={cn(
          phase === 'reading' ? 'right-10 bottom-10 opacity-0' : 'right-5 bottom-4 opacity-100',
          phase === 'clicked' && 'opacity-0'
        )}
      />
    </div>
  );
}

type ActionsPhase = 'bubble' | 'row' | 'copied';
const ACTIONS_STEPS: readonly TimelineStep<ActionsPhase>[] = [
  { at: 0, state: 'bubble' },
  { at: 800, state: 'row' },
  { at: 2000, state: 'copied' },
];

/**
 * An answer's icons on demand (ADR-208 amendment 2026-12-12): the bubble stays clean until a
 * pointer, a click, a touch or the keyboard shows its row — Reply first, then Copy and the two
 * verdicts — and copying gives clean text. Resting frame: the row shown, the copy confirmed.
 */
function BubbleActionsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(ACTIONS_STEPS, { active });
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-3/5" />
      </MiniBubble>
      <div
        className={cn(
          'flex items-center gap-2.5 self-start pl-2 text-muted-foreground transition-all duration-300',
          phase === 'bubble' ? 'translate-y-1 opacity-0' : 'translate-y-0 opacity-100'
        )}
      >
        <Reply className="h-3 w-3" />
        {phase === 'copied' ? (
          <Check className="h-3 w-3 text-primary" />
        ) : (
          <Copy className="h-3 w-3" />
        )}
        <ThumbsUp className="h-3 w-3" />
        <ThumbsDown className="h-3 w-3" />
      </div>
      <Cursor
        className={cn(
          'transition-all duration-300',
          phase === 'bubble' ? 'left-[70%] top-[75%] opacity-0' : 'left-[38%] top-[42%] opacity-100'
        )}
      />
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'absolute right-4 top-4 transition-all duration-300',
          phase === 'copied' ? 'translate-y-0 opacity-100' : '-translate-y-1 opacity-0'
        )}
      >
        {labels.copied}
      </MiniToast>
    </div>
  );
}

type SharePhase = 'bubble' | 'download' | 'menu' | 'prefill';
const SHARE_STEPS: readonly TimelineStep<SharePhase>[] = [
  { at: 0, state: 'bubble' },
  { at: 900, state: 'download' },
  { at: 2200, state: 'menu' },
  { at: 3300, state: 'prefill' },
];

/**
 * One answer, two direct exits under the bubble. Download drops a dated
 * Markdown file in one click; Share opens the device sheet and, below it, the
 * connections — where picking a name only PREFILLS the composer: the relay
 * then takes the assistant's ordinary road, confirmation included.
 */
function ShareExportScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SHARE_STEPS, { active });
  const downloaded = phase !== 'bubble';
  const sharing = phase === 'menu' || phase === 'prefill';
  const prefilled = phase === 'prefill';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <div className="flex items-start gap-2">
        <MiniBubble side="assistant" className="w-3/5 space-y-1.5">
          <SkeletonLine w="w-full" />
          <SkeletonLine w="w-2/3" />
        </MiniBubble>
        <div
          className={cn(
            'w-2/5 space-y-1 transition-all duration-300',
            sharing ? 'translate-x-0 opacity-100' : 'translate-x-2 opacity-0'
          )}
        >
          <div className="flex items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1">
            <Share2 className="h-3 w-3 text-muted-foreground" />
            <SkeletonLine w="w-3/5" />
          </div>
          <div
            className={cn(
              'flex items-center gap-1.5 rounded-md border px-2 py-1 text-px-10 transition-colors duration-300',
              prefilled
                ? 'border-primary/40 bg-primary/10 text-primary'
                : 'border-border bg-background text-foreground/80'
            )}
          >
            <Users className="h-3 w-3 shrink-0" />
            <span className="truncate">{labels.peer}</span>
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2.5 self-start pl-2 text-muted-foreground">
        <Copy className="h-3 w-3" />
        <Share2 className={cn('h-3 w-3 transition-colors', sharing && 'text-primary')} />
        <Download
          className={cn('h-3 w-3 transition-colors', phase === 'download' && 'text-primary')}
        />
        <span
          className={cn(
            'flex items-center gap-1 rounded-md border border-border bg-background px-1.5 py-0.5 text-px-10 transition-all duration-300',
            downloaded ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
          )}
        >
          <FileText className="h-3 w-3 shrink-0" />
          {labels.file}
        </span>
      </div>
      <MiniComposer
        className={cn('transition-opacity duration-300', prefilled ? 'opacity-100' : 'opacity-40')}
      >
        {prefilled ? (
          <span className="block truncate text-px-10 text-foreground/80">{labels.prefill}</span>
        ) : (
          <SkeletonLine w="w-2" />
        )}
      </MiniComposer>
    </div>
  );
}

type ImageSharePhase = 'card' | 'compose' | 'sent' | 'received';
const IMAGE_SHARE_STEPS: readonly TimelineStep<ImageSharePhase>[] = [
  { at: 0, state: 'card' },
  { at: 900, state: 'compose' },
  { at: 2100, state: 'sent' },
  { at: 2800, state: 'received' },
];

/** The miniature of a generated image — a tinted frame, never a real picture. */
function MiniPicture({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        'flex items-center justify-center rounded-md border border-border bg-gradient-to-br from-primary/25 to-primary/5',
        className
      )}
    >
      <ImageIcon className="h-4 w-4 text-primary" />
    </div>
  );
}

/**
 * A generated image goes to a connection as a COPY: the card's share button,
 * a recipient and a comment, then — on the other side — a bubble of their own
 * chat carrying the image and the comment, quoted as it was written.
 */
function ImageShareScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(IMAGE_SHARE_STEPS, { active });
  const composing = phase === 'compose' || phase === 'sent';
  const received = phase === 'received';
  return (
    <div className={cn(STAGE, 'flex-row items-center justify-center gap-3')}>
      <div className="w-2/5 space-y-1.5">
        <MiniPicture className="h-14 w-full" />
        <MiniChip pressed={phase !== 'card'} className="w-full justify-center">
          <Send className="h-3 w-3" />
        </MiniChip>
      </div>
      <div className="relative h-24 w-1/2">
        <div
          className={cn(
            'absolute inset-x-0 top-0 space-y-1.5 rounded-lg border border-border bg-background p-2 transition-all duration-300',
            composing ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
          )}
        >
          <span className="flex items-center gap-1.5 text-px-10 text-foreground/80">
            <User className="h-3 w-3 shrink-0 text-muted-foreground" />
            <span className="truncate">{labels.peer}</span>
          </span>
          <span className="block truncate text-px-10 italic text-muted-foreground">
            {labels.comment}
          </span>
          <span
            className={cn(
              'flex justify-end text-primary transition-opacity duration-300',
              phase === 'sent' ? 'opacity-100' : 'opacity-0'
            )}
          >
            <Check className="h-3 w-3" />
          </span>
        </div>
        <MiniBubble
          side="assistant"
          className={cn(
            'absolute inset-x-0 top-0 max-w-full space-y-1 border-primary/25 bg-primary/10 transition-all duration-500',
            received ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
          )}
        >
          <span className="block truncate text-px-9 text-primary">{labels.received}</span>
          <MiniPicture className="h-8 w-full" />
          <span className="block truncate italic">{labels.comment}</span>
        </MiniBubble>
      </div>
    </div>
  );
}

type KeepPhase = 'bubble' | 'kept' | 'toast' | 'gone';
const KEEP_STEPS: readonly TimelineStep<KeepPhase>[] = [
  { at: 0, state: 'bubble' },
  { at: 900, state: 'kept' },
  { at: 1300, state: 'toast' },
  { at: 2600, state: 'gone' },
];

/**
 * Keep an answer: the bookmark on the bubble fills, a toast confirms, then
 * the conversation around it fades and the kept answer stays — the whole
 * point of a copy that does not depend on the conversation.
 */
function KeepAnswerScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(KEEP_STEPS, { active });
  const kept = phase !== 'bubble';
  const gone = phase === 'gone';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble
        side="user"
        className={cn('w-3/5 self-end transition-opacity duration-500', gone && 'opacity-20')}
      >
        <SkeletonLine w="w-full" />
      </MiniBubble>
      <MiniBubble
        side="assistant"
        className={cn(
          'w-3/4 space-y-1.5 transition-all duration-500',
          gone ? 'border-primary/50 ring-1 ring-primary/30' : ''
        )}
      >
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-3/5" />
      </MiniBubble>
      <div
        className={cn(
          'flex items-center gap-2.5 self-start pl-2 text-muted-foreground transition-opacity duration-500',
          gone && 'opacity-20'
        )}
      >
        <Copy className="h-3 w-3" />
        {kept ? (
          <BookmarkCheck className="h-3 w-3 text-primary" />
        ) : (
          <Bookmark className="h-3 w-3" />
        )}
        <ThumbsUp className="h-3 w-3" />
      </div>
      <MiniToast
        icon={BookmarkCheck}
        tone="success"
        className={cn(
          'absolute right-4 top-4 transition-all duration-300',
          phase === 'toast' ? 'translate-y-0 opacity-100' : '-translate-y-1 opacity-0'
        )}
      >
        {labels.kept}
      </MiniToast>
      <span
        className={cn(
          'absolute bottom-3 left-4 text-px-10 text-muted-foreground transition-opacity duration-500',
          gone ? 'opacity-100' : 'opacity-0'
        )}
      >
        {labels.gone}
      </span>
    </div>
  );
}

type DraftSeqPhase = 'summary' | 'first' | 'confirm1' | 'second' | 'confirm2' | 'report';
const DRAFT_SEQ_STEPS: readonly TimelineStep<DraftSeqPhase>[] = [
  { at: 0, state: 'summary' },
  { at: 900, state: 'first' },
  { at: 1900, state: 'confirm1' },
  { at: 2500, state: 'second' },
  { at: 3500, state: 'confirm2' },
  { at: 4100, state: 'report' },
];

/** One draft card of the sequence: a header with its position, two labelled rows, the confirm chip. */
function MiniDraftCard({
  position,
  confirmed,
  className,
}: {
  position: string;
  confirmed: boolean;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'w-4/5 self-start overflow-hidden rounded-lg border border-border bg-background text-px-10 transition-all duration-300',
        className
      )}
    >
      <div className="flex items-center gap-1.5 border-b border-border bg-muted/60 px-2 py-1 text-muted-foreground">
        <Mail className="h-3 w-3 text-primary" />
        <span>{position}</span>
      </div>
      <div className="space-y-1 px-2 py-1.5">
        <div className="flex items-center gap-1.5">
          <User className="h-2.5 w-2.5 text-muted-foreground" />
          <SkeletonLine w="w-1/2" />
        </div>
        <div className="flex items-center gap-1.5">
          <FileText className="h-2.5 w-2.5 text-muted-foreground" />
          <SkeletonLine w="w-3/4" />
        </div>
      </div>
      <div className="flex gap-1.5 px-2 pb-1.5">
        <MiniChip pressed={confirmed}>
          <Check className="h-2.5 w-2.5" />
        </MiniChip>
        <MiniChip>
          <PenLine className="h-2.5 w-2.5" />
        </MiniChip>
      </div>
    </div>
  );
}

function DraftSequenceScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DRAFT_SEQ_STEPS, { active });
  const onFirst = phase === 'first' || phase === 'confirm1';
  const onSecond = phase === 'second' || phase === 'confirm2';
  const reported = phase === 'report';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble
        side="assistant"
        className={cn(
          'w-3/4 space-y-1 transition-colors duration-300',
          phase === 'summary' ? 'text-foreground' : 'text-muted-foreground'
        )}
      >
        <span className="font-medium">{labels.summary}</span>
        <SkeletonLine w="w-2/3" />
        <SkeletonLine w="w-1/2" />
      </MiniBubble>
      <MiniDraftCard
        position={labels.first}
        confirmed={phase === 'confirm1'}
        className={cn(onFirst ? 'translate-y-0 opacity-100' : 'absolute translate-y-2 opacity-0')}
      />
      <MiniDraftCard
        position={labels.second}
        confirmed={phase === 'confirm2'}
        className={cn(onSecond ? 'translate-y-0 opacity-100' : 'absolute translate-y-2 opacity-0')}
      />
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'self-start transition-all duration-300',
          reported ? 'translate-y-0 opacity-100' : 'absolute translate-y-1 opacity-0'
        )}
      >
        {labels.report}
      </MiniToast>
      <Cursor
        className={cn(
          phase === 'confirm1' || phase === 'confirm2'
            ? 'left-[18%] top-[78%] opacity-100'
            : 'left-[60%] top-[90%] opacity-0'
        )}
      />
    </div>
  );
}

type NetworkQuestionPhase = 'ask' | 'hover' | 'chosen' | 'resumed';
const NETWORK_QUESTION_STEPS: readonly TimelineStep<NetworkQuestionPhase>[] = [
  { at: 0, state: 'ask' },
  { at: 1400, state: 'hover' },
  { at: 2200, state: 'chosen' },
  { at: 3200, state: 'resumed' },
];

/**
 * The egress question (ADR-298): a card naming the host, three answers, the
 * middle one ("without the data") picked, then the turn going on — the point
 * of the attention is that a question is not the end of the answer.
 */
function NetworkQuestionScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(NETWORK_QUESTION_STEPS, { active });
  const chosen = phase === 'chosen' || phase === 'resumed';
  const resumed = phase === 'resumed';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <div
        className={cn(
          'w-4/5 self-start overflow-hidden rounded-lg border bg-background text-px-10 transition-colors duration-300',
          resumed ? 'border-border/50' : 'border-border'
        )}
      >
        <div className="flex items-center gap-1.5 border-b border-border bg-muted/60 px-2 py-1 text-muted-foreground">
          <Globe className="h-3 w-3 text-primary" aria-hidden="true" />
          <span className="truncate font-mono">{labels.host}</span>
        </div>
        <div className="px-2 py-1.5 text-foreground/80">{labels.question}</div>
        <div className="flex flex-wrap gap-1.5 px-2 pb-1.5">
          <MiniChip>{labels.with_data}</MiniChip>
          <MiniChip pressed={chosen}>{labels.without_data}</MiniChip>
          <MiniChip>{labels.refuse}</MiniChip>
        </div>
      </div>
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'self-start transition-all duration-300',
          resumed ? 'translate-y-0 opacity-100' : 'absolute translate-y-1 opacity-0'
        )}
      >
        {labels.resumed}
      </MiniToast>
      <Cursor
        className={cn(
          phase === 'hover' || phase === 'chosen'
            ? 'left-[40%] top-[62%] opacity-100'
            : 'left-[60%] top-[90%] opacity-0'
        )}
      />
    </div>
  );
}

type SkillProposalPhase = 'card' | 'hover' | 'installed';
const SKILL_PROPOSAL_STEPS: readonly TimelineStep<SkillProposalPhase>[] = [
  { at: 0, state: 'card' },
  { at: 1600, state: 'hover' },
  { at: 2400, state: 'installed' },
];

/** File names shown on the proposal card: code, not copy — never translated. */
const SKILL_PROPOSAL_FILES = ['SKILL.md', 'scripts/convert.py'] as const;

/**
 * A skill written in the chat is PROPOSED (ADR-327): a card naming the skill
 * and its files, the Install button the person presses, then the result. The
 * resting frame keeps the whole card with its result — the attention is that
 * nothing entered the person's skills before the click.
 */
function SkillProposalScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SKILL_PROPOSAL_STEPS, { active });
  const installed = phase === 'installed';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center')}>
      <div className="w-4/5 self-start overflow-hidden rounded-lg border border-border bg-background text-px-10">
        <div className="flex items-center gap-1.5 border-b border-border bg-muted/60 px-2 py-1">
          <Blocks className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <span className="truncate font-medium text-foreground/80">{labels.name}</span>
        </div>
        <div className="space-y-1 px-2 py-1.5">
          {SKILL_PROPOSAL_FILES.map(file => (
            <div key={file} className="flex items-center gap-1.5 text-muted-foreground">
              <FileText className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span className="truncate font-mono text-px-9">{file}</span>
            </div>
          ))}
        </div>
        <div className="flex justify-end px-2 pb-1.5">
          {installed ? (
            <span className="flex items-center gap-1 rounded-full bg-primary/15 px-1.5 py-0.5 text-px-9 font-medium text-primary">
              <Check className="h-2.5 w-2.5" aria-hidden="true" />
              {labels.installed}
            </span>
          ) : (
            <MiniChip pressed={phase === 'hover'}>{labels.install}</MiniChip>
          )}
        </div>
      </div>
      <Cursor
        className={cn(
          phase === 'hover' ? 'left-[68%] top-[72%] opacity-100' : 'left-[60%] top-[90%] opacity-0'
        )}
      />
    </div>
  );
}

type BackstagePhase = 'closed' | 'open' | 's1' | 's2' | 's3';
const BACKSTAGE_STEPS: readonly TimelineStep<BackstagePhase>[] = [
  { at: 0, state: 'closed' },
  { at: 900, state: 'open' },
  { at: 1500, state: 's1' },
  { at: 2100, state: 's2' },
  { at: 2700, state: 's3' },
];

const BACKSTAGE_ROWS = [
  { icon: Search, doneFrom: ['s1', 's2', 's3'] },
  { icon: Wrench, doneFrom: ['s2', 's3'] },
  { icon: FileText, doneFrom: ['s3'] },
] as const;

function BackstageScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(BACKSTAGE_STEPS, { active });
  const open = phase !== 'closed';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
        <SkeletonLine w="w-full" />
      </MiniBubble>
      <div className="flex items-center gap-1 self-start pl-2 text-muted-foreground">
        <ChevronRight
          className={cn('h-3 w-3 transition-transform duration-300', open && 'rotate-90')}
        />
        <SkeletonLine w="w-10" />
      </div>
      <div
        className={cn(
          'space-y-1 self-start pl-6 transition-all duration-300',
          open ? 'translate-y-0 opacity-100' : '-translate-y-1 opacity-0'
        )}
      >
        {BACKSTAGE_ROWS.map(({ icon: Icon, doneFrom }, i) => (
          <div key={i} className="flex items-center gap-1.5">
            <Icon className="h-3 w-3 text-muted-foreground" />
            <SkeletonLine w="w-16" />
            <Check
              className={cn(
                'h-3 w-3 transition-all duration-300',
                (doneFrom as readonly string[]).includes(phase)
                  ? 'scale-100 text-primary opacity-100'
                  : 'scale-50 opacity-0'
              )}
            />
          </div>
        ))}
      </div>
    </div>
  );
}

type CountPhase = 'running' | 'counted' | 'failed';
const COUNT_STEPS: readonly TimelineStep<CountPhase>[] = [
  { at: 0, state: 'running' },
  { at: 1200, state: 'counted' },
  { at: 2200, state: 'failed' },
];

/** A count drawn as a mark: the scene shows the shape of the line, never a figure. */
function CountMark() {
  return <span className="inline-block h-1.5 w-2 rounded-sm bg-primary/60" aria-hidden="true" />;
}

/**
 * Each step of an answer settles on what it did: the results found and read,
 * and a failure named on the line where it happened.
 */
function StepCountsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(COUNT_STEPS, { active });
  const counted = phase !== 'running';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
        <SkeletonLine w="w-full" />
      </MiniBubble>
      <div className="space-y-1 self-start pl-2 text-px-9 text-muted-foreground">
        <div className="flex items-center gap-1.5">
          <Mail className="h-3 w-3 shrink-0" aria-hidden="true" />
          <SkeletonLine w="w-14" />
          <span
            className={cn(
              'flex items-center gap-1 transition-opacity duration-300 motion-reduce:transition-none',
              counted ? 'opacity-100' : 'opacity-0'
            )}
          >
            <CountMark />
            {labels.found}
            <CountMark />
            {labels.read}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <Search className="h-3 w-3 shrink-0" aria-hidden="true" />
          <SkeletonLine w="w-12" />
          <span
            className={cn(
              'rounded-full border border-destructive/40 px-1 text-destructive transition-opacity duration-300 motion-reduce:transition-none',
              phase === 'failed' ? 'opacity-100' : 'opacity-0'
            )}
          >
            {labels.failed}
          </span>
        </div>
      </div>
    </div>
  );
}

type NamedWaitPhase = 'asked' | 'slow' | 'skipped' | 'answered';
const NAMED_WAIT_STEPS: readonly TimelineStep<NamedWaitPhase>[] = [
  { at: 0, state: 'asked' },
  { at: 700, state: 'slow' },
  { at: 1900, state: 'skipped' },
  { at: 2700, state: 'answered' },
];

/**
 * A personal server slow to get ready is named in a notice; left out of this
 * message, the notice says so, and the answer still arrives.
 */
function NamedWaitScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(NAMED_WAIT_STEPS, { active });
  const skipped = phase === 'skipped' || phase === 'answered';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble side="user" className="w-1/2">
        <SkeletonLine w="w-full" />
      </MiniBubble>
      <MiniToast
        icon={skipped ? CirclePause : Hourglass}
        tone={skipped ? 'info' : 'warning'}
        className={cn(
          'max-w-full self-center transition-opacity duration-300 motion-reduce:transition-none',
          phase === 'asked' ? 'opacity-0' : 'opacity-100'
        )}
      >
        <span className="min-w-0">
          <span className="font-semibold">{labels.server}</span>{' '}
          <span className="font-normal">{skipped ? labels.skipped : labels.slow}</span>
        </span>
      </MiniToast>
      <MiniBubble
        side="assistant"
        className={cn(
          'w-2/3 transition-opacity duration-300 motion-reduce:transition-none',
          phase === 'answered' ? 'opacity-100' : 'opacity-0'
        )}
      >
        <SkeletonLine w="w-full" />
      </MiniBubble>
    </div>
  );
}

type SelectPhase = 'bubble' | 'selected' | 'bar' | 'picked';
const SELECT_STEPS: readonly TimelineStep<SelectPhase>[] = [
  { at: 0, state: 'bubble' },
  { at: 800, state: 'selected' },
  { at: 1700, state: 'bar' },
  { at: 2700, state: 'picked' },
];

function SelectionActionsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SELECT_STEPS, { active });
  const selected = phase !== 'bubble';
  const barIn = phase === 'bar' || phase === 'picked';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2.5')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1.5">
        <SkeletonLine w="w-full" />
        <div
          className={cn(
            'h-2 w-1/2 rounded-full transition-colors duration-300',
            selected ? 'bg-primary/30' : 'bg-muted-foreground/15'
          )}
        />
      </MiniBubble>
      <div
        className={cn(
          'flex items-center gap-2 self-center rounded-lg border border-border bg-background px-2 py-1.5 shadow-sm transition-all duration-300',
          barIn ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        <TextSelect className="h-3 w-3 text-muted-foreground" />
        <MiniChip pressed={phase === 'picked'}>{labels.action}</MiniChip>
        <Languages className="h-3 w-3 text-muted-foreground" />
      </div>
      <Cursor
        className={cn(
          barIn && phase !== 'picked'
            ? 'left-[43%] top-[64%] opacity-100'
            : 'left-[68%] top-[38%] opacity-0'
        )}
      />
    </div>
  );
}

type PeerPhase = 'bubble' | 'actions' | 'reply' | 'prefilled';
const PEER_STEPS: readonly TimelineStep<PeerPhase>[] = [
  { at: 0, state: 'bubble' },
  { at: 900, state: 'actions' },
  { at: 1900, state: 'reply' },
  { at: 2600, state: 'prefilled' },
];

/**
 * A relayed peer message lands in its tinted bubble; Reply/Block quick
 * actions appear beneath it, Reply is picked, and the composer prefills —
 * nothing sends by itself.
 */
function PeerActionsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(PEER_STEPS, { active });
  const actionsIn = phase !== 'bubble';
  const replyPicked = phase === 'reply' || phase === 'prefilled';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1.5 border-primary/25 bg-primary/10">
        <span className="flex items-center gap-1.5">
          <Handshake className="h-3 w-3 text-primary" />
          <SkeletonLine w="w-10" className="h-1.5" />
        </span>
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-2/3" />
      </MiniBubble>
      <span
        className={cn(
          'flex gap-1.5 self-start transition-all duration-300',
          actionsIn ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        <MiniChip pressed={replyPicked}>
          <Reply className="h-3 w-3" />
          {labels.reply}
        </MiniChip>
        <MiniChip>
          <ShieldOff className="h-3 w-3" />
        </MiniChip>
      </span>
      <span
        className={cn(
          'flex h-6 items-center gap-1.5 rounded-full border border-border bg-background px-2 transition-all duration-300',
          phase === 'prefilled' ? 'opacity-100' : 'opacity-40'
        )}
      >
        <SkeletonLine
          w={phase === 'prefilled' ? 'w-24' : 'w-2'}
          className="h-1.5 transition-all duration-500"
        />
      </span>
    </div>
  );
}

type VoiceFollowsPhase = 'answer' | 'pick' | 'speak' | 'rest';
const VOICE_FOLLOWS_STEPS: readonly TimelineStep<VoiceFollowsPhase>[] = [
  { at: 0, state: 'answer' },
  { at: 900, state: 'pick' },
  { at: 1900, state: 'speak' },
  { at: 3300, state: 'rest' },
];

/**
 * The voice says what the text kept: the written answer keeps one result
 * among several, and the spoken comment names that same one — never a result
 * the answer left out.
 */
function VoiceFollowsAnswerScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(VOICE_FOLLOWS_STEPS, { active });
  const picked = phase !== 'answer';
  const speaking = phase === 'speak' || phase === 'rest';

  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <MiniBubble side="assistant" className="w-4/5 space-y-1">
        <div
          className={cn(
            'flex items-center gap-1.5 rounded-md px-1.5 py-0.5 transition-colors duration-500',
            picked ? 'bg-primary/10 text-primary' : 'text-foreground/80'
          )}
        >
          <Check className={cn('h-2.5 w-2.5 shrink-0', !picked && 'opacity-0')} />
          <span className="truncate text-px-10 font-medium">{labels.first}</span>
        </div>
        <SkeletonLine w="w-3/4" className={cn('ml-5 transition-opacity', picked && 'opacity-40')} />
        <SkeletonLine w="w-2/3" className={cn('ml-5 transition-opacity', picked && 'opacity-40')} />
      </MiniBubble>
      <div
        className={cn(
          'flex items-center gap-1.5 self-start rounded-full border border-primary/40 bg-background px-2.5 py-1 shadow-sm transition-all duration-500',
          speaking ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        <Volume2 className="h-3 w-3 shrink-0 text-primary" />
        <span className="flex items-end gap-0.5" aria-hidden="true">
          {[0, 1, 2].map(bar => (
            <span
              key={bar}
              className={cn(
                'w-0.5 rounded-full bg-primary/70',
                bar === 1 ? 'h-2.5' : 'h-1.5',
                phase === 'speak' && active && 'animate-pulse'
              )}
            />
          ))}
        </span>
        <span className="truncate text-px-10 text-foreground/80">{labels.spoken}</span>
      </div>
    </div>
  );
}

type EyesPhase = 'watch' | 'think' | 'search' | 'joy';
const EYES_STEPS: readonly TimelineStep<EyesPhase>[] = [
  { at: 0, state: 'watch' },
  { at: 1100, state: 'think' },
  { at: 2300, state: 'search' },
  { at: 3500, state: 'joy' },
];

/** One glowing Cozmo-style eye of the micro-demo, morphing per phase. */
function MiniEye({ phase, right }: { phase: EyesPhase; right?: boolean }) {
  return (
    <span
      className={cn(
        'block h-4 w-5 rounded-[5px] bg-primary shadow-[0_0_8px] shadow-primary/40',
        'transition-all duration-500 ease-out',
        phase === 'watch' && 'translate-y-0.5',
        phase === 'think' && 'h-2.5 -translate-y-0.5',
        phase === 'search' && (right ? 'translate-x-1' : '-translate-x-1'),
        phase === 'joy' && 'h-2 -translate-y-1 rounded-t-[8px] rounded-b-[2px]'
      )}
    />
  );
}

/**
 * One glowing mouth, as a FILLED shape rather than a stroke.
 *
 * The real widget draws it the same way and for the same reason: under two
 * filled, glowing eyes a hairline is a line drawing wearing a screen face. It
 * is a slab whose height and corner radii morph — flat-topped and wide for a
 * smile, a small rounded bar at rest — never a perfect half-disc.
 */
function MiniMouth({ phase }: { phase: EyesPhase }) {
  return (
    <span
      className={cn(
        'block bg-primary shadow-[0_0_6px] shadow-primary/40',
        'transition-all duration-500 ease-out',
        phase === 'joy' ? 'h-2 w-6 rounded-t-[3px] rounded-b-[10px]' : 'h-[3px] w-3 rounded-full',
        phase === 'think' && 'w-2 -rotate-6',
        phase === 'search' && 'w-2.5'
      )}
    />
  );
}

/**
 * The expressive face follows the turn: it watches the input, squints upward
 * while thinking, sweeps while searching, then smiles at the finished answer —
 * mouth included, because the mouth is what carries the register of the reply.
 */
function ExpressiveEyesScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(EYES_STEPS, { active });
  return (
    <div className={cn(STAGE, 'items-center justify-center gap-2.5')}>
      <div className="flex flex-col items-center gap-1">
        <div className="flex items-center gap-2">
          <MiniEye phase={phase} />
          <MiniEye phase={phase} right />
        </div>
        <MiniMouth phase={phase} />
      </div>
      <MiniBubble side="assistant" className="w-3/5 space-y-1">
        <SkeletonLine w={phase === 'joy' ? 'w-full' : 'w-1/3'} />
        <SkeletonLine w={phase === 'joy' ? 'w-2/3' : 'w-1/5'} className="opacity-60" />
      </MiniBubble>
    </div>
  );
}

type LivingPhase = 'rest' | 'perk' | 'sulk' | 'yawn';
const LIVING_STEPS: readonly TimelineStep<LivingPhase>[] = [
  { at: 0, state: 'rest' },
  { at: 900, state: 'perk' },
  { at: 2000, state: 'sulk' },
  { at: 3100, state: 'yawn' },
  { at: 4300, state: 'rest' },
];

/** One brow of the living-face micro-demo: faintly present at rest, arched on a perk, knitted on a sulk. */
function MiniBrow({ phase, right }: { phase: LivingPhase; right?: boolean }) {
  return (
    <span
      className={cn(
        'block h-[3px] w-4 rounded-full bg-primary/50',
        'transition-all duration-500 ease-out',
        phase === 'perk' && '-translate-y-1 bg-primary/80',
        phase === 'sulk' && (right ? '-rotate-12 translate-y-px' : 'rotate-12 translate-y-px'),
        phase === 'yawn' && '-translate-y-0.5 bg-primary/70'
      )}
    />
  );
}

/** The mouth of the living-face micro-demo: a resting line, a grin, a pout, a yawn. */
function MiniLivingMouth({ phase }: { phase: LivingPhase }) {
  return (
    <span
      className={cn(
        'block bg-primary shadow-[0_0_6px] shadow-primary/40',
        'transition-all duration-500 ease-out',
        phase === 'rest' && 'h-[3px] w-3 rounded-full',
        phase === 'perk' && 'h-1.5 w-5 rounded-t-[2px] rounded-b-[8px]',
        phase === 'sulk' && 'h-1.5 w-3.5 rotate-6 rounded-t-[8px] rounded-b-[2px]',
        phase === 'yawn' && 'h-4 w-3.5 rounded-[7px]'
      )}
    />
  );
}

/** Between two answers the face lives on its own: brows, eyes and mouth on one breath. */
function LivingFaceScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(LIVING_STEPS, { active });
  const eye = cn(
    'block h-4 w-5 rounded-[5px] bg-primary shadow-[0_0_8px] shadow-primary/40',
    'transition-all duration-500 ease-out',
    phase === 'perk' && 'h-5 -translate-y-0.5',
    phase === 'sulk' && 'h-3',
    phase === 'yawn' && 'h-1.5 translate-y-0.5'
  );
  return (
    <div className={cn(STAGE, 'items-center justify-center')}>
      <div className="flex flex-col items-center gap-1">
        <div className="flex items-center gap-3">
          <MiniBrow phase={phase} />
          <MiniBrow phase={phase} right />
        </div>
        <div className="flex items-center gap-2">
          <span className={eye} />
          <span className={eye} />
        </div>
        <MiniLivingMouth phase={phase} />
      </div>
    </div>
  );
}

type ComposedPhase = 'plain' | 'lead' | 'section' | 'tiles' | 'callout';
const COMPOSED_STEPS: readonly TimelineStep<ComposedPhase>[] = [
  { at: 0, state: 'plain' },
  { at: 1400, state: 'lead' },
  { at: 2300, state: 'section' },
  { at: 3200, state: 'tiles' },
  { at: 4300, state: 'callout' },
  { at: 6800, state: 'plain' },
];
const COMPOSED_ORDER: readonly ComposedPhase[] = ['plain', 'lead', 'section', 'tiles', 'callout'];

/** The rich HTML mode: the same answer, first as flat prose, then laid out facet by facet. */
function ComposedPageScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(COMPOSED_STEPS, { active });
  const step = COMPOSED_ORDER.indexOf(phase);
  const reveal = (from: number) =>
    cn('transition-all duration-500', step >= from ? 'opacity-100' : 'translate-y-1 opacity-0');
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble side="assistant" className="w-11/12 space-y-1.5">
        <div className={cn('space-y-1', phase === 'plain' ? 'opacity-100' : 'hidden')}>
          <SkeletonLine w="w-full" />
          <SkeletonLine w="w-4/5" />
          <SkeletonLine w="w-3/5" />
        </div>
        <div className={cn('space-y-1.5', phase === 'plain' ? 'hidden' : 'block')}>
          <div className={cn('flex items-center gap-1.5', reveal(1))}>
            <span className="h-2 w-8 rounded bg-primary/70" />
            <SkeletonLine w="w-3/5" />
          </div>
          <div className={cn('mt-1 h-2 w-1/3 rounded bg-primary/40', reveal(2))} />
          <div className={cn('grid grid-cols-3 gap-1', reveal(3))}>
            {[0, 1, 2].map(i => (
              <span
                key={i}
                className="flex flex-col items-center gap-0.5 rounded border border-border/60 p-1"
              >
                <span className="h-2 w-6 rounded bg-primary/60" />
                <span className="h-1 w-8 rounded bg-muted-foreground/30" />
              </span>
            ))}
          </div>
          <div className={cn('rounded border-l-2 border-primary/60 bg-primary/5 p-1.5', reveal(4))}>
            <SkeletonLine w="w-2/3" />
          </div>
        </div>
      </MiniBubble>
      <span className="absolute bottom-3 left-4 text-px-10 text-muted-foreground">
        {phase === 'plain' ? labels.plain : labels.composed}
      </span>
    </div>
  );
}

type CodeScrollPhase = 'start' | 'scrolling' | 'end';
const CODE_SCROLL_STEPS: readonly TimelineStep<CodeScrollPhase>[] = [
  { at: 0, state: 'start' },
  { at: 1200, state: 'scrolling' },
  { at: 2600, state: 'end' },
];

/**
 * A code line wider than the card scrolls inside it on an always-visible thin
 * bar; the right-edge fade says « there is more » until the end is reached.
 */
function CodeScrollScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(CODE_SCROLL_STEPS, { active });
  const atEnd = phase === 'end';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <MiniBubble side="assistant" className="w-11/12">
        <div className="relative overflow-hidden rounded-md border border-border bg-muted/40 p-2">
          <div
            className={cn(
              'flex w-[160%] flex-col gap-1.5 transition-transform duration-1000 ease-in-out motion-reduce:transition-none',
              atEnd ? '-translate-x-[37.5%]' : 'translate-x-0'
            )}
          >
            <span className="flex items-center gap-1">
              <span className="h-2 w-10 rounded bg-primary/60" />
              <span className="h-2 w-24 rounded bg-muted-foreground/30" />
              <span className="h-2 w-16 rounded bg-primary/40" />
              <span className="h-2 w-20 rounded bg-muted-foreground/30" />
            </span>
            <span className="flex items-center gap-1 pl-3">
              <span className="h-2 w-14 rounded bg-muted-foreground/30" />
              <span className="h-2 w-8 rounded bg-primary/40" />
              <span className="h-2 w-28 rounded bg-muted-foreground/30" />
            </span>
          </div>
          <span
            className={cn(
              'pointer-events-none absolute inset-y-0 right-0 w-8 bg-gradient-to-r from-transparent to-card transition-opacity duration-300 motion-reduce:transition-none',
              atEnd ? 'opacity-0' : 'opacity-100'
            )}
            aria-hidden="true"
          />
          <span className="mt-2 block h-1 w-full rounded-full bg-muted-foreground/15">
            <span
              className={cn(
                'block h-1 w-1/2 rounded-full bg-muted-foreground/50 transition-transform duration-1000 ease-in-out motion-reduce:transition-none',
                atEnd ? 'translate-x-full' : 'translate-x-0'
              )}
            />
          </span>
        </div>
      </MiniBubble>
    </div>
  );
}

type FullWidthPhase = 'narrow' | 'wide';
const FULL_WIDTH_STEPS: readonly TimelineStep<FullWidthPhase>[] = [
  { at: 0, state: 'narrow' },
  { at: 1200, state: 'wide' },
];

/**
 * On a phone, a table bubble aligned on its column's end grows from a bubble
 * that left a strip on its left edge to the column's whole width; the short
 * question above keeps its size.
 */
function FullWidthPhoneScene({ active }: SceneProps) {
  const wide = useLoopedTimeline(FULL_WIDTH_STEPS, { active }) === 'wide';
  return (
    <div className={cn(STAGE, 'justify-center')}>
      <PhoneFrame className="w-24">
        <div className="flex h-full flex-col items-end gap-1.5">
          <span className="h-2.5 w-1/2 rounded-full border border-primary/30 bg-primary/10" />
          <div
            className={cn(
              'grid grid-cols-3 gap-0.5 rounded-md border border-border bg-background p-1 transition-[width] duration-700 ease-out motion-reduce:transition-none',
              wide ? 'w-full' : 'w-[85%]'
            )}
          >
            {Array.from({ length: 9 }, (_, i) => (
              <span
                key={i}
                className={cn(
                  'h-1.5 rounded-sm',
                  i < 3 ? 'bg-primary/40' : 'bg-muted-foreground/20'
                )}
              />
            ))}
          </div>
        </div>
      </PhoneFrame>
    </div>
  );
}

type RecipientPhase = 'empty' | 'typed' | 'list' | 'picked';
const RECIPIENT_STEPS: readonly TimelineStep<RecipientPhase>[] = [
  { at: 0, state: 'empty' },
  { at: 700, state: 'typed' },
  { at: 1400, state: 'list' },
  { at: 2600, state: 'picked' },
];

/**
 * Recipient suggestions (ADR-321 amendment): a few letters of a name in the
 * « Send by e-mail » field, the matching contacts listed under it, and the
 * contact's ADDRESS is what lands in the field. Resting frame: the address.
 */
function RecipientSuggestScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(RECIPIENT_STEPS, { active });
  const listed = phase === 'list';
  return (
    <div className={cn(STAGE, 'justify-start gap-1.5 pt-6')}>
      <div className="flex w-full max-w-[220px] items-center gap-1.5 rounded-md border border-border bg-background px-2 py-1.5 text-px-10">
        <Mail className="h-3 w-3 shrink-0 text-muted-foreground" />
        <span className="min-w-0 flex-1 truncate text-foreground/80">
          {phase === 'picked' ? labels.address : phase === 'empty' ? '' : labels.query}
        </span>
      </div>
      <div
        className={cn(
          'w-full max-w-[220px] rounded-md border border-border bg-background p-1 shadow-sm transition-all duration-300',
          listed ? 'translate-y-0 opacity-100' : '-translate-y-1 opacity-0'
        )}
      >
        <div className="flex items-center gap-1.5 rounded bg-primary/10 px-1.5 py-1 text-px-10">
          <User className="h-3 w-3 shrink-0 text-primary" />
          <span className="truncate font-medium text-foreground/80">{labels.contact}</span>
        </div>
        <div className="flex items-center gap-1.5 px-1.5 py-1">
          <User className="h-3 w-3 shrink-0 text-muted-foreground" />
          <SkeletonLine w="w-1/2" />
        </div>
      </div>
    </div>
  );
}

type CardDetailsPhase = 'card' | 'open' | 'free';
const CARD_DETAILS_STEPS: readonly TimelineStep<CardDetailsPhase>[] = [
  { at: 0, state: 'card' },
  { at: 1100, state: 'open' },
  { at: 2000, state: 'free' },
];

/** A data card shows the first facts, then unfolds everything the source supplied. */
function CardDetailsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(CARD_DETAILS_STEPS, { active });
  const open = phase !== 'card';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center')}>
      <div className="w-full space-y-1.5 rounded-xl border border-border bg-background px-3 py-2 shadow-sm">
        <div className="flex items-center gap-2">
          <Mail className="h-3 w-3 shrink-0 text-primary" />
          <SkeletonLine w="w-1/2" className="bg-foreground/25" />
        </div>
        <SkeletonLine w="w-4/5" />
        <div className="flex items-center gap-1 text-px-10 text-muted-foreground">
          {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
          {labels.more}
        </div>
        <div
          className={cn(
            'space-y-1.5 overflow-hidden transition-all duration-500',
            open ? 'max-h-16 opacity-100' : 'max-h-0 opacity-0'
          )}
        >
          <SkeletonLine w="w-full" />
          <SkeletonLine w="w-11/12" />
          <SkeletonLine w="w-2/3" />
        </div>
      </div>
      <MiniToast
        icon={Check}
        tone="success"
        className={cn(
          'absolute bottom-2 right-4 transition-all duration-300',
          phase === 'free' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {labels.free}
      </MiniToast>
    </div>
  );
}

type CardComposePhase = 'card' | 'press' | 'composer' | 'ready';
const CARD_COMPOSE_STEPS: readonly TimelineStep<CardComposePhase>[] = [
  { at: 0, state: 'card' },
  { at: 900, state: 'press' },
  { at: 1300, state: 'composer' },
  { at: 2300, state: 'ready' },
];

/** Reply from a card: the request is prepared in the composer, never sent by the click. */
function CardComposeScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(CARD_COMPOSE_STEPS, { active });
  const composing = phase === 'composer' || phase === 'ready';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-2')}>
      <div className="flex w-full items-center gap-2 rounded-xl border border-border bg-background px-3 py-2 shadow-sm">
        <Mail className="h-3 w-3 shrink-0 text-primary" />
        <SkeletonLine w="w-1/2" />
        <MiniChip pressed={phase === 'press'} className="ml-auto">
          <Reply className="h-3 w-3" />
          {labels.reply}
        </MiniChip>
      </div>
      <MiniComposer
        className={cn('transition-opacity duration-500', composing ? 'opacity-100' : 'opacity-40')}
        trailing={<Send className="h-3 w-3 text-primary" />}
      >
        <div className="flex items-center gap-1.5">
          <MiniChip
            className={cn(
              'transition-opacity duration-300',
              composing ? 'opacity-100' : 'opacity-0'
            )}
          >
            <Mail className="h-3 w-3" />
            {labels.context}
          </MiniChip>
          {phase === 'ready' && <SkeletonLine w="w-1/3" />}
        </div>
      </MiniComposer>
      <span
        className={cn(
          'self-end pr-1 text-px-10 text-muted-foreground transition-opacity duration-500',
          phase === 'ready' ? 'opacity-100' : 'opacity-0'
        )}
      >
        {labels.draft}
      </span>
    </div>
  );
}

type ReactionPhase = 'opening' | 'chips' | 'tap' | 'heard';
const REACTION_STEPS: readonly TimelineStep<ReactionPhase>[] = [
  { at: 0, state: 'opening' },
  { at: 800, state: 'chips' },
  { at: 1700, state: 'tap' },
  { at: 2500, state: 'heard' },
];

/** The four reactions an opening offers, in the order the chat draws them. */
const REACTION_LABELS = ['thanks', 'not_now', 'avoid', 'wrong'] as const;

/**
 * A proactive discussion's opening (ADR-358) and the four reactions under it.
 * « Not now » is pressed, and the pause it buys is stated rather than implied.
 */
function DiscussionReactionsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(REACTION_STEPS, { active });
  const pressed = phase === 'tap' || phase === 'heard';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <MiniBubble side="assistant" className="w-3/4 space-y-1">
        <span className="flex items-center gap-1.5">
          <MessageCircleHeart className="h-3 w-3 shrink-0 text-primary" />
          <SkeletonLine w="w-full" />
        </span>
        <SkeletonLine w="w-4/5" />
      </MiniBubble>
      <div
        className={cn(
          'flex flex-wrap gap-1 transition-opacity duration-500',
          phase === 'opening' ? 'opacity-0' : 'opacity-100'
        )}
      >
        {REACTION_LABELS.map(key => (
          <MiniChip
            key={key}
            pressed={pressed && key === 'not_now'}
            className="px-2 py-0.5 text-px-9"
          >
            {labels[key]}
          </MiniChip>
        ))}
      </div>
      <MiniToast
        icon={CirclePause}
        tone="info"
        className={cn(
          'self-start transition-opacity duration-500',
          phase === 'heard' ? 'opacity-100' : 'opacity-0'
        )}
      >
        {labels.heard}
      </MiniToast>
    </div>
  );
}

type AssistStarsPhase = 'bar' | 'pressed' | 'list';
const ASSIST_STARS_STEPS: readonly TimelineStep<AssistStarsPhase>[] = [
  { at: 0, state: 'bar' },
  { at: 1000, state: 'pressed' },
  { at: 1700, state: 'list' },
];

/**
 * The yellow stars that end a bar open what LIA can do on what is on the screen: a list under a
 * bar that kept its width. The resting frame is the list.
 */
function AssistStarsScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(ASSIST_STARS_STEPS, { active });
  const offers = [labels.sum_up, labels.translate, labels.read_aloud];
  return (
    <div className={cn(STAGE, 'justify-start gap-1.5 pt-3')}>
      <div className="flex w-full max-w-[220px] items-center gap-2 rounded-md border border-border bg-background px-2 py-1.5 shadow-sm">
        <SkeletonLine w="w-16" />
        <span className="ml-auto flex items-center gap-2 text-muted-foreground">
          <Reply className="h-3 w-3" aria-hidden="true" />
          <Trash2 className="h-3 w-3" aria-hidden="true" />
          <span
            className={cn(
              'flex h-5 w-5 items-center justify-center rounded-md transition-colors duration-300 motion-reduce:transition-none',
              phase !== 'bar' && 'bg-muted'
            )}
          >
            <AssistStars className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
        </span>
      </div>
      <div
        className={cn(
          'w-full max-w-[220px] divide-y divide-border rounded-md border border-border bg-background text-px-10 shadow-sm transition-all duration-300 motion-reduce:transition-none',
          phase === 'list' ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
        )}
      >
        {offers.map(offer => (
          <div key={offer} className="flex items-center gap-1.5 px-2 py-1">
            <AssistStars className="h-3 w-3 shrink-0" aria-hidden="true" />
            <span className="truncate text-foreground/80">{offer}</span>
          </div>
        ))}
      </div>
      <Cursor
        className={cn('left-[76%] top-[24%]', phase === 'bar' ? 'opacity-0' : 'opacity-100')}
      />
    </div>
  );
}

type PricedAnswerPhase = 'asking' | 'answered' | 'priced';
const PRICED_ANSWER_STEPS: readonly TimelineStep<PricedAnswerPhase>[] = [
  { at: 0, state: 'asking' },
  { at: 1200, state: 'answered' },
  { at: 2200, state: 'priced' },
];

/** What a click asked of LIA stands beside its answer with what it cost: the resting frame. */
function PricedAnswerScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(PRICED_ANSWER_STEPS, { active });
  return (
    <div className={cn(STAGE, 'gap-2')}>
      <div className="w-full max-w-[220px] rounded-md border border-border bg-background px-2.5 py-2 shadow-sm">
        <span className="flex items-center gap-1.5 text-px-10 font-medium text-foreground/80">
          <AssistStars className="h-3 w-3 shrink-0" aria-hidden="true" />
          {labels.summary}
        </span>
        <div
          className={cn(
            'mt-2 space-y-1.5 transition-opacity duration-500 motion-reduce:transition-none',
            phase === 'asking' ? 'opacity-0' : 'opacity-100'
          )}
        >
          <SkeletonLine w="w-full" />
          <SkeletonLine w="w-5/6" />
          <SkeletonLine w="w-2/3" />
        </div>
      </div>
      <div className="flex w-full max-w-[220px] justify-end">
        <MiniChip
          className={cn(
            'transition-all duration-300 motion-reduce:transition-none',
            phase === 'priced' ? 'scale-100 opacity-100' : 'scale-75 opacity-0'
          )}
        >
          <Coins className="h-3 w-3 text-muted-foreground" aria-hidden="true" />
          {labels.cost}
        </MiniChip>
      </div>
    </div>
  );
}

type CardToolPhase = 'card' | 'press' | 'open';
const CARD_TOOL_STEPS: readonly TimelineStep<CardToolPhase>[] = [
  { at: 0, state: 'card' },
  { at: 1100, state: 'press' },
  { at: 1800, state: 'open' },
];

/**
 * A mail card in the chat is clicked by its title, and the Tools open that
 * very message beside it, its row highlighted: the card names the record,
 * the tool holds it.
 */
function CardOpensToolScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(CARD_TOOL_STEPS, { active });
  const open = phase === 'open';
  return (
    <div className={cn(STAGE, 'flex-row gap-3')}>
      <div className="w-32 space-y-1.5 rounded-lg border border-border bg-background p-2 shadow-sm">
        <span
          className={cn(
            'flex items-center gap-1.5 text-px-10 font-medium',
            phase === 'card' ? 'text-foreground/80' : 'text-primary underline'
          )}
        >
          <Mail className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span className="truncate">{labels.card}</span>
        </span>
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-2/3" />
      </div>
      <div
        className={cn(
          'w-28 space-y-1.5 rounded-lg border border-border bg-background p-2 shadow-sm transition-all duration-500 motion-reduce:transition-none',
          open ? 'translate-x-0 opacity-100' : 'translate-x-4 opacity-0'
        )}
      >
        <span className="flex items-center gap-1.5 text-px-10 font-semibold text-primary">
          <Wrench className="h-3 w-3" aria-hidden="true" />
          {labels.tool}
        </span>
        <div className="rounded bg-primary/10 px-1.5 py-1">
          <SkeletonLine w="w-full" className="bg-primary/30" />
        </div>
        <SkeletonLine w="w-3/4" />
      </div>
      <Cursor
        className={cn(
          phase === 'press' ? 'left-[24%] top-[36%] opacity-100' : 'left-[40%] top-[72%] opacity-0'
        )}
      />
    </div>
  );
}

type MailStandingPhase = 'list' | 'answered' | 'drafted' | 'received';
const MAIL_STANDING_STEPS: readonly TimelineStep<MailStandingPhase>[] = [
  { at: 0, state: 'list' },
  { at: 900, state: 'answered' },
  { at: 1700, state: 'drafted' },
  { at: 2500, state: 'received' },
];
const MAIL_STANDING_RANK: Record<MailStandingPhase, number> = {
  list: 0,
  answered: 1,
  drafted: 2,
  received: 3,
};

/** One listed mail and the word that says where it stands. */
function MailStandingRow({
  badge,
  shown,
  pending,
}: {
  badge: string;
  shown: boolean;
  pending?: boolean;
}) {
  return (
    <div className="flex items-center gap-2 rounded-md border border-border bg-background px-2 py-1">
      <Mail className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
      <SkeletonLine w="w-10" />
      <span
        className={cn(
          'ml-auto shrink-0 truncate rounded-full px-1.5 py-0.5 text-px-9 font-medium transition-opacity duration-300 motion-reduce:transition-none',
          pending ? 'bg-warning/10 text-warning' : 'bg-primary/10 text-primary',
          shown ? 'opacity-100' : 'opacity-0'
        )}
      >
        {badge}
      </span>
    </div>
  );
}

/**
 * Three listed mails take their standing one after the other: answered, a reply
 * left as a draft, a reply received. The resting frame shows the three.
 */
function MailStandingScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(MAIL_STANDING_STEPS, { active });
  const rank = MAIL_STANDING_RANK[phase];
  return (
    <div className={STAGE}>
      <div className="flex w-full max-w-[230px] flex-col gap-1">
        <MailStandingRow badge={labels.answered} shown={rank >= 1} />
        <MailStandingRow badge={labels.drafted} shown={rank >= 2} pending />
        <MailStandingRow badge={labels.received} shown={rank >= 3} />
      </div>
    </div>
  );
}

type BubbleOriginPhase = 'thread' | 'interest' | 'reminder';
const BUBBLE_ORIGIN_STEPS: readonly TimelineStep<BubbleOriginPhase>[] = [
  { at: 0, state: 'thread' },
  { at: 800, state: 'interest' },
  { at: 1800, state: 'reminder' },
];
const BUBBLE_ORIGIN_RANK: Record<BubbleOriginPhase, number> = {
  thread: 0,
  interest: 1,
  reminder: 2,
};

/** Two notifications, each tinted by where it comes from: an interest green, a reminder red. */
function BubbleOriginScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(BUBBLE_ORIGIN_STEPS, { active });
  const rank = BUBBLE_ORIGIN_RANK[phase];
  return (
    <div className={cn(STAGE, 'gap-1.5')}>
      <MiniBubble side="user">
        <SkeletonLine w="w-16" />
      </MiniBubble>
      <MiniBubble
        side="assistant"
        className={cn(
          'flex items-center gap-1.5 border-success/20 bg-success/10 transition-opacity duration-500 motion-reduce:transition-none',
          rank >= BUBBLE_ORIGIN_RANK.interest ? 'opacity-100' : 'opacity-0'
        )}
      >
        <Sparkles className="h-3 w-3 shrink-0 text-success" aria-hidden="true" />
        {labels.interest}
      </MiniBubble>
      <MiniBubble
        side="assistant"
        className={cn(
          'flex items-center gap-1.5 border-destructive/25 bg-destructive/10 transition-opacity duration-500 motion-reduce:transition-none',
          rank >= BUBBLE_ORIGIN_RANK.reminder ? 'opacity-100' : 'opacity-0'
        )}
      >
        <BellRing className="h-3 w-3 shrink-0 text-destructive" aria-hidden="true" />
        {labels.reminder}
      </MiniBubble>
    </div>
  );
}

export const RESPOND_SCENES: Readonly<Record<string, SceneComponent>> = {
  bubble_origin: BubbleOriginScene,
  mail_standing: MailStandingScene,
  discussion_reactions: DiscussionReactionsScene,
  card_details: CardDetailsScene,
  card_compose: CardComposeScene,
  card_opens_tool: CardOpensToolScene,
  voice_follows_answer: VoiceFollowsAnswerScene,
  expressive_eyes: ExpressiveEyesScene,
  living_face: LivingFaceScene,
  composed_page: ComposedPageScene,
  code_scroll: CodeScrollScene,
  full_width_phone: FullWidthPhoneScene,
  followup_chips: FollowupChipsScene,
  scroll_return: ScrollReturnScene,
  bubble_actions: BubbleActionsScene,
  selection_actions: SelectionActionsScene,
  share_export: ShareExportScene,
  recipient_suggest: RecipientSuggestScene,
  image_share: ImageShareScene,
  keep_answer: KeepAnswerScene,
  draft_sequence: DraftSequenceScene,
  network_question: NetworkQuestionScene,
  skill_proposal: SkillProposalScene,
  backstage: BackstageScene,
  peer_actions: PeerActionsScene,
  step_counts: StepCountsScene,
  named_wait: NamedWaitScene,
  assist_stars: AssistStarsScene,
  priced_answer: PricedAnswerScene,
};
