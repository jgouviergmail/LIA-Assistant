/**
 * Scenes of section 01 — "When you write": draft persistence, slash
 * commands, screenshot paste, drag-and-drop, a reply kept for later, words
 * that wait for the answer in progress. Each scene is a looped,
 * timer-driven micro-demo built from the shared primitives; the last phase
 * is the designed resting frame (shown under prefers-reduced-motion).
 */

'use client';

import {
  ArrowUp,
  Bookmark,
  CheckCircle2,
  Copy,
  Clock,
  FileText,
  Image as ImageIcon,
  Images,
  Library,
  Paperclip,
  Plus,
  Reply,
  RotateCw,
  Search,
  Settings,
  SlidersHorizontal,
  Undo2,
  X,
} from '@/lib/icons';
import { MonochromeIcons } from '@/lib/icon-style-context';

import { cn } from '@/lib/utils';

import {
  Cursor,
  KeyCap,
  MiniBubble,
  MiniChip,
  MiniComposer,
  MiniSettingRow,
  SkeletonLine,
  STAGE,
} from './primitives';
import type { SceneComponent, SceneProps } from './scene-types';
import { useLoopedTimeline, type TimelineStep } from './useLoopedTimeline';

type DraftPhase = 'typed' | 'refreshing' | 'restored';
const DRAFT_STEPS: readonly TimelineStep<DraftPhase>[] = [
  { at: 0, state: 'typed' },
  { at: 1800, state: 'refreshing' },
  { at: 2600, state: 'restored' },
];

function DraftSurvivesScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(DRAFT_STEPS, { active });
  return (
    <div className={STAGE}>
      <div
        className={cn(
          'w-full max-w-[220px] transition-opacity duration-300',
          phase === 'refreshing' && 'opacity-25'
        )}
      >
        <MiniComposer trailing={<ArrowUp className="h-3 w-3 text-primary" />}>
          <span className="block truncate text-px-10 text-foreground/80">{labels.typing}</span>
        </MiniComposer>
      </div>
      <RotateCw
        className={cn(
          'absolute h-4 w-4 text-muted-foreground transition-opacity duration-300',
          phase === 'refreshing' ? 'opacity-100' : 'opacity-0',
          phase === 'refreshing' && active && 'animate-spin'
        )}
      />
      <CheckCircle2
        className={cn(
          'absolute right-6 top-4 h-4 w-4 text-primary transition-all duration-300',
          phase === 'restored' ? 'scale-100 opacity-100' : 'scale-50 opacity-0'
        )}
      />
    </div>
  );
}

type SlashPhase = 'idle' | 'open' | 'row1' | 'row2';
const SLASH_STEPS: readonly TimelineStep<SlashPhase>[] = [
  { at: 0, state: 'idle' },
  { at: 700, state: 'open' },
  { at: 1500, state: 'row1' },
  { at: 2300, state: 'row2' },
];

function SlashCommandsScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(SLASH_STEPS, { active });
  const open = phase !== 'idle';
  return (
    <div className={STAGE}>
      <div
        className={cn(
          'mb-2 w-full max-w-[200px] space-y-1 transition-all duration-300',
          open ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0'
        )}
      >
        <MiniSettingRow icon={Search} highlighted={phase === 'row1'} />
        <MiniSettingRow icon={SlidersHorizontal} highlighted={phase === 'row2'} />
        <MiniSettingRow icon={Settings} />
      </div>
      <div className="w-full max-w-[220px]">
        <MiniComposer>
          <span className="flex items-center gap-1.5">
            <KeyCap>/</KeyCap>
            <SkeletonLine w="w-10" />
          </span>
        </MiniComposer>
      </div>
    </div>
  );
}

type PastePhase = 'idle' | 'pressed' | 'pasted';
const PASTE_STEPS: readonly TimelineStep<PastePhase>[] = [
  { at: 0, state: 'idle' },
  { at: 900, state: 'pressed' },
  { at: 1700, state: 'pasted' },
];

function PasteScreenshotScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(PASTE_STEPS, { active });
  return (
    <div className={STAGE}>
      <div className="mb-3 flex items-center gap-1">
        <KeyCap className={cn(phase === 'pressed' && 'border-primary/60 text-primary')}>
          Ctrl
        </KeyCap>
        <KeyCap className={cn(phase === 'pressed' && 'border-primary/60 text-primary')}>V</KeyCap>
      </div>
      <div className="w-full max-w-[220px]">
        <MiniComposer>
          <span className="flex items-center gap-2">
            <span
              className={cn(
                'flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-primary/40 bg-primary/10 transition-all duration-300',
                phase === 'pasted' ? 'scale-100 opacity-100' : 'scale-50 opacity-0'
              )}
            >
              <ImageIcon className="h-3 w-3 text-primary" />
            </span>
            <SkeletonLine w="w-16" />
          </span>
        </MiniComposer>
      </div>
    </div>
  );
}

type DropPhase = 'idle' | 'dragging' | 'over' | 'dropped';
const DROP_STEPS: readonly TimelineStep<DropPhase>[] = [
  { at: 0, state: 'idle' },
  { at: 600, state: 'dragging' },
  { at: 1500, state: 'over' },
  { at: 2300, state: 'dropped' },
];

function DropZoneScene({ active }: SceneProps) {
  const phase = useLoopedTimeline(DROP_STEPS, { active });
  const flying = phase === 'dragging' || phase === 'over';
  return (
    <div className={STAGE}>
      <div
        className={cn(
          'flex h-16 w-full max-w-[220px] items-center justify-center rounded-lg border-2 border-dashed transition-colors duration-300',
          phase === 'over' ? 'border-primary/70 bg-primary/5' : 'border-border'
        )}
      >
        <FileText
          className={cn(
            'absolute h-5 w-5 text-muted-foreground transition-all duration-700 ease-out',
            phase === 'idle' && 'left-6 top-4 opacity-0',
            flying && 'left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 opacity-100',
            phase === 'dropped' && 'left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 opacity-0'
          )}
        />
        <span
          className={cn(
            'flex items-center gap-1.5 rounded-full border border-primary/40 bg-primary/10 px-2.5 py-1 transition-all duration-300',
            phase === 'dropped' ? 'scale-100 opacity-100' : 'scale-75 opacity-0'
          )}
        >
          <FileText className="h-3 w-3 text-primary" />
          <SkeletonLine w="w-10" className="bg-primary/25" />
        </span>
      </div>
    </div>
  );
}

type PickPhase = 'closed' | 'menu' | 'list' | 'attached';
const PICK_STEPS: readonly TimelineStep<PickPhase>[] = [
  { at: 0, state: 'closed' },
  { at: 700, state: 'menu' },
  { at: 1700, state: 'list' },
  { at: 3000, state: 'attached' },
];

/**
 * The « + » opens a menu; its second entry lists the person's own indexed
 * documents (a paused space badged, never hidden); a tick attaches a copy.
 */
function KnowledgePickScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(PICK_STEPS, { active });
  const open = phase === 'menu';
  const listing = phase === 'list';
  return (
    <div className={cn(STAGE, 'justify-end gap-2 pb-3')}>
      <div
        className={cn(
          'w-full max-w-[220px] rounded-md border border-border bg-background p-1 text-px-10 shadow-sm transition-all duration-300 motion-reduce:transition-none',
          open ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-1 opacity-0'
        )}
      >
        <div className="flex items-center gap-1.5 rounded px-1.5 py-1 text-muted-foreground">
          <Paperclip className="h-3 w-3" aria-hidden="true" />
          {labels.file}
        </div>
        <div className="flex items-center gap-1.5 rounded bg-primary/10 px-1.5 py-1 text-primary">
          <Library className="h-3 w-3" aria-hidden="true" />
          {labels.spaces}
        </div>
      </div>
      <div
        className={cn(
          'w-full max-w-[220px] divide-y divide-border rounded-md border border-border bg-background text-px-10 shadow-sm transition-all duration-300 motion-reduce:transition-none',
          listing ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-1 opacity-0'
        )}
      >
        {[0, 1].map(i => (
          <div key={i} className="flex items-center gap-2 px-2 py-1.5">
            <span
              className={cn(
                'flex h-3 w-3 shrink-0 items-center justify-center rounded-sm border',
                i === 0 ? 'border-primary bg-primary text-primary-foreground' : 'border-border'
              )}
            >
              {i === 0 && (
                <MonochromeIcons>
                  <CheckCircle2 className="h-2.5 w-2.5" aria-hidden="true" />
                </MonochromeIcons>
              )}
            </span>
            <FileText className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
            <SkeletonLine w={i === 0 ? 'w-16' : 'w-12'} />
            {i === 0 && (
              <span className="ml-auto rounded-full border border-border px-1 text-px-8 text-muted-foreground">
                {labels.paused}
              </span>
            )}
          </div>
        ))}
      </div>
      <div className="w-full max-w-[220px]">
        <MiniComposer
          trailing={<Plus className={cn('h-3 w-3 text-primary', open && 'rotate-45')} />}
        >
          <span className="flex items-center gap-2">
            <span
              className={cn(
                'flex h-5 items-center gap-1 rounded-full border border-primary/40 bg-primary/10 px-1.5 transition-all duration-300 motion-reduce:transition-none',
                phase === 'attached' ? 'scale-100 opacity-100' : 'scale-75 opacity-0'
              )}
            >
              <FileText className="h-3 w-3 text-primary" aria-hidden="true" />
              <SkeletonLine w="w-8" className="bg-primary/25" />
            </span>
            <SkeletonLine w="w-12" />
          </span>
        </MiniComposer>
      </div>
    </div>
  );
}

type BringPhase = 'closed' | 'menu' | 'attached';
const BRING_STEPS: readonly TimelineStep<BringPhase>[] = [
  { at: 0, state: 'closed' },
  { at: 700, state: 'menu' },
  { at: 2000, state: 'attached' },
];

/**
 * The « + » also brings back what the person kept — a kept answer, a file LIA
 * made for them — as a copy joining the message; the original stays put.
 */
function BringBackScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(BRING_STEPS, { active });
  const open = phase === 'menu';
  return (
    <div className={cn(STAGE, 'justify-end gap-2 pb-3')}>
      <div
        className={cn(
          'w-full max-w-[220px] rounded-md border border-border bg-background p-1 text-px-10 shadow-sm transition-all duration-300 motion-reduce:transition-none',
          open ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-1 opacity-0'
        )}
      >
        <div className="flex items-center gap-1.5 rounded bg-primary/10 px-1.5 py-1 text-primary">
          <Bookmark className="h-3 w-3" aria-hidden="true" />
          {labels.bookmark}
        </div>
        <div className="flex items-center gap-1.5 rounded px-1.5 py-1 text-muted-foreground">
          <Images className="h-3 w-3" aria-hidden="true" />
          {labels.generated}
        </div>
      </div>
      <div className="w-full max-w-[220px]">
        <MiniComposer
          trailing={<Plus className={cn('h-3 w-3 text-primary', open && 'rotate-45')} />}
        >
          <span className="flex items-center gap-2">
            <span
              className={cn(
                'flex h-5 items-center gap-1 rounded-full border border-primary/40 bg-primary/10 px-1.5 transition-all duration-300 motion-reduce:transition-none',
                phase === 'attached' ? 'scale-100 opacity-100' : 'scale-75 opacity-0'
              )}
            >
              <Bookmark className="h-3 w-3 text-primary" aria-hidden="true" />
              <SkeletonLine w="w-8" className="bg-primary/25" />
            </span>
            <SkeletonLine w="w-12" />
          </span>
        </MiniComposer>
      </div>
    </div>
  );
}

type SendUndoPhase = 'written' | 'holding' | 'pointing';
const SEND_UNDO_STEPS: readonly TimelineStep<SendUndoPhase>[] = [
  { at: 0, state: 'written' },
  { at: 800, state: 'holding' },
  { at: 1900, state: 'pointing' },
];

/**
 * « Send » holds the message on the page for a moment: the resting frame is the
 * notice that can still take it back.
 */
function SendUndoScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(SEND_UNDO_STEPS, { active });
  const held = phase !== 'written';
  return (
    <div className={cn(STAGE, 'gap-2')}>
      <div
        className={cn(
          'w-full max-w-[220px] transition-opacity duration-300 motion-reduce:transition-none',
          held && 'opacity-25'
        )}
      >
        <MiniComposer trailing={<ArrowUp className="h-3 w-3 text-primary" />}>
          <SkeletonLine w="w-2/3" />
        </MiniComposer>
      </div>
      <div
        className={cn(
          'flex w-full max-w-[220px] items-center gap-2 rounded-lg border border-border bg-background px-2.5 py-1.5 text-px-10 shadow-sm transition-opacity duration-300 motion-reduce:transition-none',
          held ? 'opacity-100' : 'opacity-0'
        )}
      >
        <span className="min-w-0 flex-1 truncate text-muted-foreground">{labels.sending}</span>
        <span className="flex shrink-0 items-center gap-0.5 font-semibold text-primary">
          <Undo2 className="h-3 w-3" aria-hidden="true" />
          {labels.undo}
        </span>
      </div>
      <Cursor
        className={cn('left-[68%] top-[66%]', phase === 'pointing' ? 'opacity-100' : 'opacity-0')}
      />
    </div>
  );
}

type ReplyDraftPhase = 'writing' | 'kept' | 'thread';
const REPLY_DRAFT_STEPS: readonly TimelineStep<ReplyDraftPhase>[] = [
  { at: 0, state: 'writing' },
  { at: 1500, state: 'kept' },
  { at: 2300, state: 'thread' },
];

/**
 * A reply set aside: « Draft » closes the composer, and the conversation keeps it under the
 * message it answers, its quote and its file with it. The resting frame is that row.
 */
function ReplyAsDraftScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(REPLY_DRAFT_STEPS, { active });
  const filed = phase === 'thread';
  return (
    <div className={cn(STAGE, 'gap-2')}>
      <div className="w-full max-w-[220px] space-y-1.5 rounded-md border border-border bg-background px-2.5 py-2 shadow-sm">
        <SkeletonLine w="w-3/4" />
        <SkeletonLine w="w-1/2" />
      </div>
      <div className="relative h-11 w-full max-w-[220px]">
        <div
          className={cn(
            'absolute inset-0 flex items-center gap-2 rounded-md border border-border bg-background px-2.5 shadow-sm transition-opacity duration-300 motion-reduce:transition-none',
            filed ? 'opacity-0' : 'opacity-100'
          )}
        >
          <div className="min-w-0 flex-1 space-y-1.5">
            <SkeletonLine w="w-2/3" />
            <SkeletonLine w="w-1/3" />
          </div>
          <MiniChip pressed={phase === 'kept'}>{labels.draft}</MiniChip>
        </div>
        <div
          className={cn(
            'absolute inset-0 flex items-center gap-2 rounded-md border border-primary/40 bg-primary/5 px-2.5 transition-opacity duration-300 motion-reduce:transition-none',
            filed ? 'opacity-100' : 'opacity-0'
          )}
        >
          <Reply className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <SkeletonLine w="w-16" className="bg-primary/25" />
          <span className="ml-auto flex shrink-0 items-center gap-1 text-px-10 font-medium text-primary">
            <Paperclip className="h-3 w-3" aria-hidden="true" />
            {labels.draft}
          </span>
        </div>
      </div>
    </div>
  );
}

type WaitingPhase = 'answering' | 'waiting' | 'sent';
const WAITING_STEPS: readonly TimelineStep<WaitingPhase>[] = [
  { at: 0, state: 'answering' },
  { at: 1400, state: 'waiting' },
  { at: 3200, state: 'sent' },
];

/**
 * Words written while an answer is still coming wait under the thread, marked as
 * waiting, and leave by themselves once the answer is done. The resting frame is
 * the message sent, under the complete answer.
 */
function WaitingMessageScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(WAITING_STEPS, { active });
  const sent = phase === 'sent';
  return (
    <div className={cn(STAGE, 'items-stretch justify-center gap-1.5')}>
      <div className="w-3/5 space-y-1.5 self-start rounded-2xl rounded-tl-[5px] border border-border bg-background px-3 py-2">
        <SkeletonLine w="w-full" />
        <SkeletonLine w="w-4/5" />
        <SkeletonLine
          w="w-2/3"
          className={cn(
            'transition-opacity duration-500 motion-reduce:transition-none',
            sent ? 'opacity-100' : 'opacity-0'
          )}
        />
      </div>
      <div
        className={cn(
          'flex max-w-[85%] items-center gap-1.5 self-end rounded-2xl rounded-br-[5px] border px-3 py-1.5 text-px-10 transition-all duration-300 motion-reduce:transition-none',
          phase === 'answering' && 'translate-y-1 border-transparent opacity-0',
          phase === 'waiting' && 'border-dashed border-primary/50 bg-background',
          sent && 'border-primary/30 bg-primary/10'
        )}
      >
        <span className="truncate">{labels.typing}</span>
        {phase === 'waiting' && (
          <span className="flex shrink-0 items-center gap-1 text-px-9 font-medium text-primary">
            <Clock className="h-3 w-3" aria-hidden="true" />
            {labels.waiting}
          </span>
        )}
      </div>
    </div>
  );
}

type ReplyPhase = 'read' | 'hover' | 'banner' | 'typed' | 'sent';
const REPLY_STEPS: readonly TimelineStep<ReplyPhase>[] = [
  { at: 0, state: 'read' },
  { at: 900, state: 'hover' },
  { at: 1900, state: 'banner' },
  { at: 3000, state: 'typed' },
  { at: 4300, state: 'sent' },
];

/**
 * Reply to any answer (ADR-381 amendment 2026-12-11): « Reply » is the first icon under an
 * answer; pressed, the answer stands above the field with a cross, and the sent message carries
 * its « In reply to » line. Resting frame: the reply sent, the banner gone.
 */
function ReplyBannerScene({ active, labels }: SceneProps) {
  const phase = useLoopedTimeline(REPLY_STEPS, { active });
  const iconsShown = phase === 'hover' || phase === 'banner';
  const banner = phase === 'banner' || phase === 'typed';
  const sent = phase === 'sent';
  return (
    <div className={cn(STAGE, 'justify-end gap-1 pb-2')}>
      <div className="flex w-full max-w-[15rem] flex-col gap-1">
        <div className="flex flex-col items-start gap-0.5">
          <MiniBubble side="assistant">{labels.answer}</MiniBubble>
          <span
            className={cn(
              'flex items-center gap-1 pl-1 text-muted-foreground transition-opacity duration-300',
              iconsShown ? 'opacity-100' : 'opacity-0'
            )}
          >
            <Reply
              className={cn('h-3 w-3', phase === 'banner' && 'text-primary')}
              aria-hidden="true"
            />
            <Copy className="h-3 w-3" aria-hidden="true" />
          </span>
        </div>
        <div
          className={cn(
            'flex flex-col items-end transition-all duration-300 motion-reduce:transition-none',
            sent ? 'max-h-12 opacity-100' : 'max-h-0 opacity-0'
          )}
        >
          <span className="pr-1 text-px-9 text-muted-foreground">↩ {labels.in_reply}</span>
          <MiniBubble side="user">{labels.question}</MiniBubble>
        </div>
        <div
          className={cn(
            'flex items-center gap-1.5 rounded-md border border-border bg-muted px-2 py-1 text-px-9 transition-all duration-300 motion-reduce:transition-none',
            banner ? 'max-h-8 opacity-100' : 'max-h-0 border-transparent py-0 opacity-0'
          )}
        >
          <Reply className="h-3 w-3 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 flex-1 truncate">
            <span className="font-semibold">{labels.in_reply}</span> · {labels.answer}
          </span>
          <X className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
        </div>
        <MiniComposer>
          {phase === 'typed' ? (
            <span className="text-px-10 text-foreground/80">{labels.question}</span>
          ) : undefined}
        </MiniComposer>
      </div>
      <Cursor
        className={cn(
          phase === 'read' ? 'left-[70%] top-[60%] opacity-0' : 'opacity-100',
          (phase === 'hover' || phase === 'banner') && 'left-[19%] top-[38%]',
          (phase === 'typed' || phase === 'sent') && 'left-[80%] top-[86%] opacity-0'
        )}
      />
    </div>
  );
}

export const WRITE_SCENES: Readonly<Record<string, SceneComponent>> = {
  draft_survives: DraftSurvivesScene,
  waiting_message: WaitingMessageScene,
  slash_commands: SlashCommandsScene,
  paste_screenshot: PasteScreenshotScene,
  drop_zone: DropZoneScene,
  knowledge_pick: KnowledgePickScene,
  bring_back: BringBackScene,
  send_undo: SendUndoScene,
  reply_as_draft: ReplyAsDraftScene,
  reply_banner: ReplyBannerScene,
};
