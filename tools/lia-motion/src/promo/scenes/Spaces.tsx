/**
 * Section « spaces » (beats 144-271, 72-136 s): « Tes espaces à toi. » The five spaces of v6.0.0,
 * twelve seconds each, each playing its own gesture on its own page beside a picture of the
 * moment it serves: Writing (a proposal in tracked changes, accepted), Media (tonight's
 * programmes, a film kept and a reminder, the cinema), the Theatre (a rehearsal and the coach's
 * wording), the Language Quarter (an order in Italian, corrected, and a word for the notebook)
 * and Focus (a shared timer, then the recap).
 *
 * The inbox's riser opens it on the full bars; the groove follows, a riser lifts the Theatre into
 * the full bars, and the groove again ends on the riser into the breakdown (`timing.ts`). Every
 * frame comes from `spaces/timeline.ts`.
 */
import React from 'react';
import { Sequence, useCurrentFrame } from 'remotion';
import { Clapperboard, Drama, Languages as LanguagesIcon, PenLine, Timer, type LucideIcon } from 'lucide-react';
import { COPY } from '../copy';
import { BOUNCY, clamp, easeIn, pop, ramp } from '../motion';
import { KineticBlock } from '../parts/Type';
import { Companion, type CompanionCue } from '../parts/Companion';
import { Focus } from './spaces/Focus';
import { Languages } from './spaces/Languages';
import { Media } from './spaces/Media';
import { Theatre } from './spaces/Theatre';
import { Writing } from './spaces/Writing';
import { LEAD, OPENER, SLOTS } from './spaces/timeline';

const TILE_ICONS: LucideIcon[] = [PenLine, Clapperboard, Drama, LanguagesIcon, Timer];

const OPENER_CUES: CompanionCue[] = [
  { at: 0, expression: 'joy' },
  { at: 0, gaze: { x: -0.4, y: -0.1 } },
  { at: 50, gesture: 'perk' },
];

/** « Tes espaces à toi. » and the five spaces, one tile each, before the first window flies in. */
function Opener() {
  const f = useCurrentFrame();
  // Gone before the first window crosses the title's place.
  const leave = ramp(f, SLOTS.opener.length - 28, 18, easeIn);
  return (
    <div style={{ position: 'absolute', inset: 0, opacity: 1 - leave, transform: `translateY(${-40 * leave}px)` }}>
      <KineticBlock frame={f} start={OPENER.title} lines={COPY.spaces.title} x={960} y={250} size={128} align="center" slam />
      <div style={{ position: 'absolute', left: 0, right: 0, top: 610, display: 'flex', justifyContent: 'center', gap: 34 }}>
        {COPY.spaces.tiles.map((name, i) => {
          const Icon = TILE_ICONS[i];
          const show = pop(f, OPENER.tiles[i], BOUNCY);
          return (
            <div
              key={name}
              style={{
                width: 220,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                gap: 14,
                opacity: clamp(show * 1.5),
                transform: `translateY(${(1 - show) * 50}px) scale(${0.8 + 0.2 * show})`,
              }}
            >
              <span
                style={{
                  width: 104,
                  height: 104,
                  borderRadius: 28,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  background: 'linear-gradient(140deg, #6366f1, #0ea5e9)',
                  boxShadow: '0 18px 46px rgba(14,165,233,0.4)',
                }}
              >
                <Icon size={56} color="#fff" strokeWidth={2} />
              </span>
              <span style={{ fontSize: 26, fontWeight: 700, color: '#e8eefc', textAlign: 'center', lineHeight: 1.2 }}>{name}</span>
            </div>
          );
        })}
      </div>
      <div style={{ position: 'absolute', left: 1660, top: 120, opacity: clamp(pop(f, 10, BOUNCY) * 1.4) }}>
        <Companion id="spaces-bip" frame={f} size={200} cues={OPENER_CUES} />
      </div>
    </div>
  );
}

/** A space's scene, flying in LEAD frames before its slot. */
function Slot({ slot, children }: { slot: { at: number; length: number }; children: React.ReactNode }) {
  return (
    <Sequence from={slot.at - LEAD} durationInFrames={slot.length + LEAD + 12} layout="none">
      {children}
    </Sequence>
  );
}

export function Spaces() {
  return (
    <>
      <Sequence from={0} durationInFrames={SLOTS.opener.length + 14} layout="none">
        <Opener />
      </Sequence>
      <Slot slot={SLOTS.writing}>
        <Writing />
      </Slot>
      <Slot slot={SLOTS.media}>
        <Media />
      </Slot>
      <Slot slot={SLOTS.theatre}>
        <Theatre />
      </Slot>
      <Slot slot={SLOTS.languages}>
        <Languages />
      </Slot>
      <Slot slot={SLOTS.focus}>
        <Focus />
      </Slot>
    </>
  );
}
